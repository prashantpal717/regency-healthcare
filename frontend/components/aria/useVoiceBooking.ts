"use client";

/**
 * useVoiceBooking — turn-based voice-only appointment booking.
 *
 * Lets a semi-literate patient complete a full appointment booking
 * through conversation alone, never touching a form field. Aria speaks
 * each prompt (TTS), listens for the answer (Whisper STT via the
 * backend, falling back to Web Speech when an `OPENAI_API_KEY` isn't
 * available), and runs the captured text through the backend's
 * stateless slot extractor (``/api/aria/booking/extract``).
 *
 * The state machine is deliberately client-side and stateless on the
 * server. The slots dict + step cursor lives in this hook; each turn
 * is a single round-trip extract call. That keeps the backend a pure
 * function over (field, text) → value, which makes it easy to test and
 * easy to swap in a smarter LLM extractor later without touching the
 * UI.
 *
 * Steps
 * -----
 * ``specialty`` → ``city`` → ``doctor_pick`` → ``date`` → ``slot_pick``
 *             → ``name`` → ``phone`` → ``phone_confirm`` → ``complaint``
 *             → ``confirm`` → ``booking`` → ``done``.
 *
 * After three consecutive failures on any step the machine signals
 * ``needsFallback = true``. The UI is expected to react by rendering
 * the manual ``<BookingFlow>`` form as an escape hatch — voice-first,
 * but not voice-only.
 */

import { useCallback, useRef, useState } from "react";
import {
  ariaApi,
  type AriaBookingDoctor,
  type AriaBookingSlot,
  type AriaBookingAvailableDate,
  type AriaBookingResponse,
  type VoiceBookingField,
} from "@/lib/api";

/** State machine cursor. Linear, but with retry-in-place semantics. */
export type VoiceBookingStep =
  | "idle"
  | "specialty"
  | "city"
  | "doctor_pick"
  | "date"
  | "slot_pick"
  | "name"
  | "phone"
  | "phone_confirm"
  | "complaint"
  | "confirm"
  | "booking"
  | "done"
  | "failed";

/** All slots the machine fills. Once `complaint` lands, every field
 *  except `booking_reference` is populated and `bookingConfirm` fires. */
export interface VoiceBookingSlots {
  specialty: string | null;
  city: string | null;
  doctor: AriaBookingDoctor | null;
  date: string | null;     // ISO YYYY-MM-DD
  slot: AriaBookingSlot | null;
  name: string | null;
  phone: string | null;
  complaint: string | null;
}

/** Structured feedback emitted after each turn. The panel maps
 *  ``messageKey`` to an i18n string and speaks it via TTS. The bump
 *  counter ``id`` makes the panel's "speak this" effect trigger even
 *  when the message text doesn't change (e.g. two consecutive
 *  ``retry-date`` events) — without it the second "I didn't catch
 *  that" would be silent. */
export type VoiceFeedbackKey =
  | "ack-specialty" | "ack-city" | "ack-doctor"
  | "ack-date" | "ack-slot"
  | "ack-name" | "ack-phone" | "ack-phone-redo" | "ack-complaint"
  | "next-doctor" | "prev-doctor" | "next-slot" | "prev-slot"
  | "restarted"
  | "retry-specialty" | "retry-city" | "retry-doctor"
  | "retry-date" | "retry-slot"
  | "retry-name" | "retry-phone" | "retry-yesno" | "retry-complaint"
  | "no-doctors" | "no-slots";

export interface VoiceBookingFeedback {
  /** Key into ``t.aria.booking.voice.{ack|retry}`` — panel does the i18n. */
  messageKey: VoiceFeedbackKey;
  /** Substitution variables (e.g. ``{value: "Cardiology"}``). */
  vars?: Record<string, string>;
  /** Drives the colour of the visible chip. */
  tone: "ok" | "retry" | "warn";
  /** Monotonic — increments each turn. The panel watches this to know
   *  it should speak again even if the key matches the previous one. */
  id: number;
}

const INITIAL_SLOTS: VoiceBookingSlots = {
  specialty: null,
  city: null,
  doctor: null,
  date: null,
  slot: null,
  name: null,
  phone: null,
  complaint: null,
};

/**
 * Failure budget per step. Three retries before we suggest the
 * fallback form. Kept aggressive on purpose — three is enough to
 * forgive a stray cough, not so many that a patient with a thick
 * accent rage-quits.
 */
const MAX_FAILURES = 3;

interface UseVoiceBookingOpts {
  locale: "en" | "hi";
}

export interface UseVoiceBookingReturn {
  step: VoiceBookingStep;
  slots: VoiceBookingSlots;
  doctorCandidates: AriaBookingDoctor[];
  slotCandidates: AriaBookingSlot[];
  /** M19.6 — calendar projection for the currently-picked doctor.
   *  Only days within the next 14 with at least one bookable slot
   *  are returned (sorted chronologically). Populated when the date
   *  step is entered + cleared when the panel resets / cancels. */
  availableDates: AriaBookingAvailableDate[];
  isLoadingDates: boolean;
  /** 0-based cursor inside the current candidate list. UI shows the
   *  current candidate; "next" / "अगला" advances; "yes" picks. */
  candidateIndex: number;
  feedback: VoiceBookingFeedback | null;
  failures: number;
  needsFallback: boolean;
  isProcessing: boolean;
  isBooking: boolean;
  bookingResult: AriaBookingResponse | null;
  /** Begin a new voice booking conversation. */
  start: () => void;
  /** Feed one voice turn through the machine — text is the STT output. */
  submitVoice: (text: string) => Promise<void>;
  /** Cycle to the next candidate (used by "next" voice command or a UI button). */
  cycleCandidate: (delta: number) => void;
  /** Abandon the voice booking and return to chat. */
  cancel: () => void;
  /** Reset failure counter (e.g. after the user switches step manually). */
  resetFailures: () => void;
  /** Retry the final booking after a `failed` terminal state. */
  retryBooking: () => void;
  /** M19.6 — tap-to-pick paths bypass the STT + extractor round-trip.
   *  Patient taps a doctor card / date chip / slot chip directly.
   *  Voice still works in parallel via ``submitVoice``. */
  pickDoctor: (index: number) => Promise<void>;
  pickDate:   (isoDate: string) => Promise<void>;
  pickSlot:   (index: number) => void;
}

export function useVoiceBooking(opts: UseVoiceBookingOpts): UseVoiceBookingReturn {
  const [step, setStep] = useState<VoiceBookingStep>("idle");
  const [slots, setSlots] = useState<VoiceBookingSlots>(INITIAL_SLOTS);
  const [doctorCandidates, setDoctorCandidates] = useState<AriaBookingDoctor[]>([]);
  const [slotCandidates, setSlotCandidates] = useState<AriaBookingSlot[]>([]);
  // M19.6 — available-dates projection. Fetched when the date step is
  // entered so the panel can render a chip grid of valid days.
  const [availableDates, setAvailableDates] = useState<AriaBookingAvailableDate[]>([]);
  const [isLoadingDates, setIsLoadingDates] = useState(false);
  const [candidateIndex, setCandidateIndex] = useState(0);
  const [feedback, setFeedback] = useState<VoiceBookingFeedback | null>(null);
  const [failures, setFailures] = useState(0);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isBooking, setIsBooking] = useState(false);
  const [bookingResult, setBookingResult] = useState<AriaBookingResponse | null>(null);

  // Pending phone digits awaiting verbal confirmation. Held outside
  // `slots` so a "no, that's wrong" turn doesn't accidentally re-trigger
  // a downstream step.
  const [pendingPhone, setPendingPhone] = useState<string | null>(null);

  // Monotonic counter so the panel's "speak this" effect re-fires even
  // when two consecutive feedback events have the same key (e.g. two
  // "retry-date" in a row).
  const feedbackIdRef = useRef(0);

  /** Mark a successful extraction and emit "ok" feedback. The panel
   *  reads ``messageKey`` (an i18n key under ``t.aria.booking.voice.ack``)
   *  and speaks the corresponding string. */
  const advance = useCallback(
    (next: VoiceBookingStep, key: VoiceFeedbackKey, vars?: Record<string, string>) => {
      setStep(next);
      setFailures(0);
      setCandidateIndex(0);
      feedbackIdRef.current += 1;
      setFeedback({ messageKey: key, vars, tone: "ok", id: feedbackIdRef.current });
    },
    [],
  );

  /** Record a retry, bump the failure counter, emit warn feedback. The
   *  panel speaks the localized retry string so the patient knows what
   *  to do (the M19.1 fix — previously retries were silent). */
  const retry = useCallback((key: VoiceFeedbackKey) => {
    setFailures((n) => n + 1);
    feedbackIdRef.current += 1;
    setFeedback({ messageKey: key, tone: "retry", id: feedbackIdRef.current });
  }, []);

  /** Emit a "cycle to neighbouring candidate" feedback. Distinct from
   *  ``advance`` because the step doesn't change — we just want a
   *  spoken prompt for the new candidate. */
  const sideStep = useCallback((key: VoiceFeedbackKey, vars?: Record<string, string>) => {
    feedbackIdRef.current += 1;
    setFeedback({ messageKey: key, vars, tone: "ok", id: feedbackIdRef.current });
  }, []);

  const start = useCallback(() => {
    setStep("specialty");
    setSlots(INITIAL_SLOTS);
    setDoctorCandidates([]);
    setSlotCandidates([]);
    setAvailableDates([]);
    setCandidateIndex(0);
    setFeedback(null);
    setFailures(0);
    setIsBooking(false);
    setBookingResult(null);
    setPendingPhone(null);
  }, []);

  const cancel = useCallback(() => {
    setStep("idle");
    setSlots(INITIAL_SLOTS);
    setDoctorCandidates([]);
    setSlotCandidates([]);
    setAvailableDates([]);
    setCandidateIndex(0);
    setFeedback(null);
    setFailures(0);
    setPendingPhone(null);
  }, []);

  /** M19.6 — Fetch the calendar projection for a doctor. Called when
   *  the patient picks a doctor (either by voice "yes" or by tapping a
   *  card) so the date-step UI can render only valid days. Stays a
   *  best-effort call: if the fetch fails, the patient can still type
   *  a date via voice and the existing retry path handles "no slots". */
  const fetchAvailableDates = useCallback(async (doctorId: string) => {
    setIsLoadingDates(true);
    try {
      const res = await ariaApi.bookingAvailableDates(doctorId, 14);
      setAvailableDates(res.dates);
    } catch {
      setAvailableDates([]); // soft-fail — voice flow still works
    } finally {
      setIsLoadingDates(false);
    }
  }, []);

  const resetFailures = useCallback(() => setFailures(0), []);

  /** M19.2 — retry after a `failed` terminal state without rewinding
   *  the entire conversation. Used by the "Try again" button on the
   *  failure card. Pulls the patient back to `confirm` so they can
   *  hear the readback and say "yes" again. If the underlying slot
   *  was lost to another booking, the second attempt will also fail
   *  but at least the patient gets a clear retry affordance. */
  const retryBooking = useCallback(() => {
    setBookingResult(null);
    setIsBooking(false);
    setStep("confirm");
    setFailures(0);
    feedbackIdRef.current += 1;
    setFeedback({ messageKey: "restarted", tone: "warn", id: feedbackIdRef.current });
  }, []);

  const cycleCandidate = useCallback(
    (delta: number) => {
      const list = step === "doctor_pick" ? doctorCandidates : step === "slot_pick" ? slotCandidates : [];
      if (list.length === 0) return;
      setCandidateIndex((i) => ((i + delta) % list.length + list.length) % list.length);
    },
    [step, doctorCandidates, slotCandidates],
  );

  // ── Core: one voice turn → state advance ─────────────────────────────
  const submitVoice = useCallback(
    async (text: string) => {
      if (!text.trim()) return;
      setIsProcessing(true);
      try {
        switch (step) {
          case "specialty": {
            const r = await ariaApi.bookingExtract({ field: "specialty", text, locale: opts.locale });
            if (r.value) {
              setSlots((s) => ({ ...s, specialty: r.value }));
              advance("city", "ack-specialty", { value: r.value });
            } else {
              retry("retry-specialty");
            }
            break;
          }
          case "city": {
            const r = await ariaApi.bookingExtract({ field: "city", text, locale: opts.locale });
            if (r.value) {
              setSlots((s) => ({ ...s, city: r.value }));
              // Kick off doctor search — we land on doctor_pick once
              // the candidates arrive.
              const res = await ariaApi.bookingSearch({
                specialty: slots.specialty ?? undefined,
                city: r.value,
              });
              if (res.doctors.length === 0) {
                retry("no-doctors");
              } else {
                setDoctorCandidates(res.doctors);
                advance("doctor_pick", "ack-city", { value: r.value });
              }
            } else {
              retry("retry-city");
            }
            break;
          }
          case "doctor_pick": {
            // First try yes/no — quickest path.
            const yn = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (yn.value === "yes") {
              const picked = doctorCandidates[candidateIndex];
              if (picked) {
                setSlots((s) => ({ ...s, doctor: picked }));
                advance("date", "ack-doctor", { value: picked.full_name });
                // M19.6 — kick off the available-dates fetch so the
                // date-step UI can render valid days when it mounts.
                void fetchAvailableDates(picked.id);
              }
              break;
            }
            if (yn.value === "no") {
              // "no" with no further info just cycles to next candidate.
              cycleCandidate(1);
              sideStep("next-doctor");
              break;
            }
            // Else try index extraction (with doctor names as candidates
            // so "Dr. Sharma" resolves correctly).
            const idx = await ariaApi.bookingExtract({
              field: "index",
              text,
              locale: opts.locale,
              candidates: doctorCandidates.map((d) => d.full_name),
            });
            if (idx.value === "+1") { cycleCandidate(1); sideStep("next-doctor"); break; }
            if (idx.value === "-1") { cycleCandidate(-1); sideStep("prev-doctor"); break; }
            if (idx.value !== null) {
              const i = parseInt(idx.value, 10);
              if (Number.isFinite(i) && doctorCandidates[i]) {
                setCandidateIndex(i);
                setSlots((s) => ({ ...s, doctor: doctorCandidates[i] }));
                advance("date", "ack-doctor", { value: doctorCandidates[i].full_name });
                void fetchAvailableDates(doctorCandidates[i].id);
                break;
              }
            }
            retry("retry-doctor");
            break;
          }
          case "date": {
            const r = await ariaApi.bookingExtract({ field: "date", text, locale: opts.locale });
            if (!r.value) {
              retry("retry-date");
              break;
            }
            // M19.1: use the FRESH doctor selection captured in
            // `doctorCandidates[candidateIndex]` rather than reading
            // `slots.doctor` from the closure. When the doctor was
            // picked just one turn ago via "yes", `slots.doctor` IS the
            // picked doctor — but if there's any chance of a race where
            // the user fires a date utterance immediately after picking
            // (e.g. their STT engine fired a queued event), the closure
            // could still hold the previous render's slots.
            const doc = slots.doctor ?? doctorCandidates[candidateIndex];
            if (!doc) {
              // Genuinely no doctor — kick the patient back to
              // doctor_pick rather than silently hanging.
              retry("retry-doctor");
              break;
            }
            setSlots((s) => ({ ...s, date: r.value }));
            try {
              const res = await ariaApi.bookingSlots(doc.id, r.value);
              if (res.slots.length === 0) {
                retry("no-slots");
              } else {
                setSlotCandidates(res.slots);
                advance("slot_pick", "ack-date", { value: r.value });
              }
            } catch (err) {
              // Network or 4xx fetching slots — surface as retry so the
              // patient can pick a different day instead of staring at a
              // dead panel.
              // eslint-disable-next-line no-console
              console.warn("voice booking: slots fetch failed", err);
              retry("no-slots");
            }
            break;
          }
          case "slot_pick": {
            const yn = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (yn.value === "yes") {
              const picked = slotCandidates[candidateIndex];
              if (picked) {
                setSlots((s) => ({ ...s, slot: picked }));
                advance("name", "ack-slot", { value: picked.start_time });
              }
              break;
            }
            if (yn.value === "no") {
              cycleCandidate(1);
              sideStep("next-slot");
              break;
            }
            const idx = await ariaApi.bookingExtract({
              field: "index",
              text,
              locale: opts.locale,
              candidates: slotCandidates.map((s) => s.start_time),
            });
            if (idx.value === "+1") { cycleCandidate(1); sideStep("next-slot"); break; }
            if (idx.value === "-1") { cycleCandidate(-1); sideStep("prev-slot"); break; }
            if (idx.value !== null) {
              const i = parseInt(idx.value, 10);
              if (Number.isFinite(i) && slotCandidates[i]) {
                setCandidateIndex(i);
                setSlots((s) => ({ ...s, slot: slotCandidates[i] }));
                advance("name", "ack-slot", { value: slotCandidates[i].start_time });
                break;
              }
            }
            retry("retry-slot");
            break;
          }
          case "name": {
            const r = await ariaApi.bookingExtract({ field: "name", text, locale: opts.locale });
            if (r.value) {
              setSlots((s) => ({ ...s, name: r.value }));
              advance("phone", "ack-name", { value: r.value });
            } else {
              retry("retry-name");
            }
            break;
          }
          case "phone": {
            const r = await ariaApi.bookingExtract({ field: "phone", text, locale: opts.locale });
            if (r.value) {
              setPendingPhone(r.value);
              advance("phone_confirm", "ack-phone", { value: r.value });
            } else {
              retry("retry-phone");
            }
            break;
          }
          case "phone_confirm": {
            const r = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (r.value === "yes" && pendingPhone) {
              setSlots((s) => ({ ...s, phone: pendingPhone }));
              setPendingPhone(null);
              advance("complaint", "ack-phone", { value: pendingPhone });
            } else if (r.value === "no") {
              // User says the number is wrong — go back a step.
              setPendingPhone(null);
              setStep("phone");
              setFailures(0);
              feedbackIdRef.current += 1;
              setFeedback({ messageKey: "ack-phone-redo", tone: "warn", id: feedbackIdRef.current });
            } else {
              retry("retry-yesno");
            }
            break;
          }
          case "complaint": {
            const r = await ariaApi.bookingExtract({ field: "complaint", text, locale: opts.locale });
            if (r.value) {
              setSlots((s) => ({ ...s, complaint: r.value }));
              advance("confirm", "ack-complaint", { value: r.value });
            } else {
              retry("retry-complaint");
            }
            break;
          }
          case "confirm": {
            const r = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (r.value === "yes") {
              // M19.2 — guard against double-submit: if we're already in
              // the booking transition (e.g. the patient said "yes" twice
              // quickly), don't fire another bookingConfirm. The first
              // one will succeed (or fail) and update step.
              if (isBooking) break;
              // Defensive: every slot must be present before we POST.
              if (!slots.doctor || !slots.slot || !slots.name || !slots.phone || !slots.complaint) {
                retry("retry-yesno");
                break;
              }
              setStep("booking");
              setIsBooking(true);
              try {
                const res = await ariaApi.bookingConfirm({
                  doctor_id: slots.doctor.id,
                  slot_id: slots.slot.id,
                  patient_name: slots.name,
                  patient_phone: slots.phone,
                  chief_complaint: slots.complaint,
                  language: opts.locale,
                  consent_given: true,
                });
                setBookingResult(res);
                setStep(res.success ? "done" : "failed");
              } catch (err: any) {
                // Surface the actual error so the panel can show
                // something more useful than "Booking failed". Common
                // sources: 409 (slot already booked), 422 (pydantic
                // validation), network timeout.
                const raw = err?.body ?? err?.message ?? "";
                let message = "Booking failed";
                try {
                  const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
                  message = parsed?.detail ?? parsed?.message ?? err?.message ?? "Booking failed";
                } catch {
                  message = err?.message ?? "Booking failed";
                }
                setBookingResult({
                  success: false,
                  appointment_id: null,
                  message,
                  booking_reference: null,
                });
                setStep("failed");
              } finally {
                setIsBooking(false);
              }
            } else if (r.value === "no") {
              // Bail — restart from specialty.
              start();
              feedbackIdRef.current += 1;
              setFeedback({ messageKey: "restarted", tone: "warn", id: feedbackIdRef.current });
            } else {
              retry("retry-yesno");
            }
            break;
          }
          default:
            break;
        }
      } finally {
        setIsProcessing(false);
      }
    },
    // We intentionally read from slots/doctorCandidates/etc directly (not
    // refs) — every transition re-reads them and the state is small.
    [
      step, slots, doctorCandidates, slotCandidates, candidateIndex,
      pendingPhone, advance, retry, sideStep, cycleCandidate, opts.locale, start,
      fetchAvailableDates,
    ],
  );

  // ── M19.6 — Tap-to-pick paths ────────────────────────────────────────
  // Bypass the STT + extractor round-trip when the patient taps a card
  // / chip on the panel. Each path mirrors the corresponding voice
  // success branch — same state mutations, same ack feedback — so the
  // patient can fluidly mix voice and tap without the state machine
  // noticing the difference.

  const pickDoctor = useCallback(
    async (index: number) => {
      const picked = doctorCandidates[index];
      if (!picked || step !== "doctor_pick") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, doctor: picked }));
      advance("date", "ack-doctor", { value: picked.full_name });
      void fetchAvailableDates(picked.id);
    },
    [doctorCandidates, step, advance, fetchAvailableDates],
  );

  const pickDate = useCallback(
    async (isoDate: string) => {
      if (step !== "date") return;
      const doc = slots.doctor ?? doctorCandidates[candidateIndex];
      if (!doc) {
        retry("retry-doctor");
        return;
      }
      setSlots((s) => ({ ...s, date: isoDate }));
      setIsProcessing(true);
      try {
        const res = await ariaApi.bookingSlots(doc.id, isoDate);
        if (res.slots.length === 0) {
          // Should be rare — the date came from `availableDates` which
          // already filters to days with slots — but a race-condition
          // could empty the day between the projection and the pick.
          retry("no-slots");
        } else {
          setSlotCandidates(res.slots);
          advance("slot_pick", "ack-date", { value: isoDate });
        }
      } catch {
        retry("no-slots");
      } finally {
        setIsProcessing(false);
      }
    },
    [step, slots.doctor, doctorCandidates, candidateIndex, advance, retry],
  );

  const pickSlot = useCallback(
    (index: number) => {
      const picked = slotCandidates[index];
      if (!picked || step !== "slot_pick") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, slot: picked }));
      advance("name", "ack-slot", { value: picked.start_time });
    },
    [slotCandidates, step, advance],
  );

  return {
    step,
    slots,
    doctorCandidates,
    slotCandidates,
    availableDates,
    isLoadingDates,
    candidateIndex,
    feedback,
    failures,
    needsFallback: failures >= MAX_FAILURES,
    isProcessing,
    isBooking,
    bookingResult,
    start,
    submitVoice,
    cycleCandidate,
    cancel,
    resetFailures,
    retryBooking,
    pickDoctor,
    pickDate,
    pickSlot,
  };
}
