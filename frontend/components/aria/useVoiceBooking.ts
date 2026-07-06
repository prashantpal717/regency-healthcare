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
 * ``consent`` → ``mode`` → ``specialty`` → ``city`` → ``doctor_pick`` →
 * (OPD: ``session_pick`` | Teleconsult: ``date`` → ``slot_pick``) →
 * ``phone`` → ``phone_confirm`` → ``otp_verify`` →
 * (roster empty: ``name`` | roster of 1: ``patient_confirm`` |
 * roster of many: ``patient_pick``) → ``complaint`` →
 * ``confirm`` → ``booking`` → ``done``.
 *
 * Phase 1 fix (2026-07): ``consent`` used to not exist at all — the
 * machine fired every booking with ``consent_given: true`` hardcoded,
 * regardless of what the patient actually said. It's now a real first
 * step gated on a spoken "yes"/"haan", and the captured value (not a
 * constant) is what ships on `bookingConfirm`. ``mode`` used to not
 * exist either — every booking silently went through the Teleconsult
 * slot mechanism; OPD now books a real token via `session_pick`
 * (`opd_booking_service`), matching WhatsApp / front-desk.
 *
 * Phase 3 fix (2026-07): identity used to be free-text name + phone with
 * zero verification — anyone could book under any number. `phone` now
 * moves earlier (right after the doctor/session/slot pick) and is
 * followed by a real OTP round-trip (`otp_verify`, reusing the same
 * `POST /api/auth/otp/send` + `POST /api/appointments/identify` the
 * formal booking flow already trusts) before any name is even asked —
 * an existing family member can be picked straight from the phone's
 * roster (`patient_confirm`/`patient_pick`) without retyping/re-saying
 * their name at all.
 *
 * After three consecutive failures on any step the machine signals
 * ``needsFallback = true``. The UI is expected to react by rendering
 * the manual ``<BookingFlow>`` form as an escape hatch — voice-first,
 * but not voice-only.
 */

import { useCallback, useRef, useState } from "react";
import {
  ariaApi,
  authApi,
  appointmentsApi,
  type AriaBookingDoctor,
  type AriaBookingSlot,
  type AriaBookingAvailableDate,
  type AriaOpdSession,
  type AriaBookingResponse,
  type VoiceBookingField,
  type PatientRosterEntry,
} from "@/lib/api";

export type ConsultMode = "opd" | "teleconsult";

/** State machine cursor. Linear, but with retry-in-place semantics. */
export type VoiceBookingStep =
  | "idle"
  | "consent"
  | "mode"
  | "specialty"
  | "city"
  | "doctor_pick"
  | "date"
  | "slot_pick"
  | "session_pick"
  | "phone"
  | "phone_confirm"
  | "otp_verify"
  | "patient_confirm"
  | "patient_pick"
  | "name"
  | "complaint"
  | "confirm"
  | "booking"
  | "done"
  | "failed";

/** All slots the machine fills. Once `complaint` lands, every field
 *  except `booking_reference` is populated and `bookingConfirm` fires. */
export interface VoiceBookingSlots {
  mode: ConsultMode | null;
  specialty: string | null;
  city: string | null;
  doctor: AriaBookingDoctor | null;
  date: string | null;     // ISO YYYY-MM-DD — Teleconsult only
  slot: AriaBookingSlot | null;        // Teleconsult only
  session: AriaOpdSession | null;      // OPD only — token queue, not a clock time
  // Phase 3 — identity. `phone` is OTP-verified before `bookingConfirm`
  // ever fires (see `otp_verify`). `patientId` is set when the patient
  // picked an existing family member from their phone's roster; `name`
  // covers both that case (for read-back) and the "new patient" case.
  name: string | null;
  phone: string | null;
  patientId: string | null;
  complaint: string | null;
}

/** Structured feedback emitted after each turn. The panel maps
 *  ``messageKey`` to an i18n string and speaks it via TTS. The bump
 *  counter ``id`` makes the panel's "speak this" effect trigger even
 *  when the message text doesn't change (e.g. two consecutive
 *  ``retry-date`` events) — without it the second "I didn't catch
 *  that" would be silent. */
export type VoiceFeedbackKey =
  | "ack-consent" | "ack-mode"
  | "ack-specialty" | "ack-city" | "ack-doctor"
  | "ack-date" | "ack-slot" | "ack-session"
  | "ack-name" | "ack-phone" | "ack-phone-redo" | "ack-complaint"
  | "ack-otp" | "ack-patient"
  | "next-doctor" | "prev-doctor" | "next-slot" | "prev-slot"
  | "next-session" | "prev-session" | "next-patient" | "prev-patient"
  | "restarted" | "declined"
  | "retry-consent" | "retry-mode"
  | "retry-specialty" | "retry-city" | "retry-doctor"
  | "retry-date" | "retry-slot" | "retry-session"
  | "retry-name" | "retry-phone" | "retry-yesno" | "retry-complaint"
  | "retry-otp" | "retry-patient"
  | "no-doctors" | "no-slots" | "no-sessions";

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
  mode: null,
  specialty: null,
  city: null,
  doctor: null,
  date: null,
  slot: null,
  session: null,
  name: null,
  phone: null,
  patientId: null,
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
  /** Real, spoken-and-captured DPDP consent — not a hardcoded constant.
   *  This is what ships as `consent_given` on `bookingConfirm`. */
  consentGiven: boolean;
  doctorCandidates: AriaBookingDoctor[];
  slotCandidates: AriaBookingSlot[];
  /** OPD sessions (token queue) for the picked doctor — parallel to
   *  `slotCandidates` but for the OPD mode. */
  sessionCandidates: AriaOpdSession[];
  /** Phase 3 — the phone's patient roster once OTP-verified (0, 1, or
   *  many — drives `patient_confirm` vs `patient_pick`). */
  patientCandidates: PatientRosterEntry[];
  /** M19.6 — calendar projection for the currently-picked doctor.
   *  Only days within the next 14 with at least one bookable slot
   *  are returned (sorted chronologically). Populated when the date
   *  step is entered + cleared when the panel resets / cancels. */
  availableDates: AriaBookingAvailableDate[];
  isLoadingDates: boolean;
  isLoadingSessions: boolean;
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
  /** Tap-to-pick for the consent step (accept / decline buttons). */
  pickConsent: (accepted: boolean) => void;
  /** Tap-to-pick for the mode step (In-person / Video buttons). */
  pickMode: (mode: ConsultMode) => Promise<void>;
  /** Tap-to-pick for an OPD session chip. */
  pickSession: (index: number) => void;
  /** Tap-to-pick for a roster entry at `patient_pick`. */
  pickPatient: (index: number) => void;
}

export function useVoiceBooking(opts: UseVoiceBookingOpts): UseVoiceBookingReturn {
  const [step, setStep] = useState<VoiceBookingStep>("idle");
  const [slots, setSlots] = useState<VoiceBookingSlots>(INITIAL_SLOTS);
  // Real captured consent — flips true only on an explicit spoken/tapped
  // affirmation in the `consent` step. Never defaulted to true.
  const [consentGiven, setConsentGiven] = useState(false);
  const [doctorCandidates, setDoctorCandidates] = useState<AriaBookingDoctor[]>([]);
  const [slotCandidates, setSlotCandidates] = useState<AriaBookingSlot[]>([]);
  const [sessionCandidates, setSessionCandidates] = useState<AriaOpdSession[]>([]);
  const [patientCandidates, setPatientCandidates] = useState<PatientRosterEntry[]>([]);
  // M19.6 — available-dates projection. Fetched when the date step is
  // entered so the panel can render a chip grid of valid days.
  const [availableDates, setAvailableDates] = useState<AriaBookingAvailableDate[]>([]);
  const [isLoadingDates, setIsLoadingDates] = useState(false);
  const [isLoadingSessions, setIsLoadingSessions] = useState(false);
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
    // Phase 1 fix — consent is now the real first step, not skipped.
    setStep("consent");
    setSlots(INITIAL_SLOTS);
    setConsentGiven(false);
    setDoctorCandidates([]);
    setSlotCandidates([]);
    setSessionCandidates([]);
    setPatientCandidates([]);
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
    setConsentGiven(false);
    setDoctorCandidates([]);
    setSlotCandidates([]);
    setSessionCandidates([]);
    setPatientCandidates([]);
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

  /** OPD counterpart of `fetchAvailableDates` — fetches bookable
   *  sessions (token queue) instead of clock-time slots. Called once a
   *  doctor is picked in OPD mode. */
  const fetchSessions = useCallback(async (doctorId: string) => {
    setIsLoadingSessions(true);
    try {
      const res = await ariaApi.doctorSessions(doctorId, 14);
      setSessionCandidates(res.opd_sessions);
    } catch {
      setSessionCandidates([]);
    } finally {
      setIsLoadingSessions(false);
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
      const list =
        step === "doctor_pick" ? doctorCandidates
        : step === "slot_pick" ? slotCandidates
        : step === "session_pick" ? sessionCandidates
        : step === "patient_pick" ? patientCandidates
        : [];
      if (list.length === 0) return;
      setCandidateIndex((i) => ((i + delta) % list.length + list.length) % list.length);
    },
    [step, doctorCandidates, slotCandidates, sessionCandidates, patientCandidates],
  );

  // ── Core: one voice turn → state advance ─────────────────────────────
  const submitVoice = useCallback(
    async (text: string) => {
      if (!text.trim()) return;
      setIsProcessing(true);
      try {
        switch (step) {
          case "consent": {
            // Phase 1 fix — real spoken affirmative required before any
            // PII or booking action. "no" cancels the flow outright
            // rather than looping — a declined consent isn't a retry case.
            const r = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (r.value === "yes") {
              setConsentGiven(true);
              advance("mode", "ack-consent");
            } else if (r.value === "no") {
              setConsentGiven(false);
              feedbackIdRef.current += 1;
              setFeedback({ messageKey: "declined", tone: "warn", id: feedbackIdRef.current });
              setStep("idle");
            } else {
              retry("retry-consent");
            }
            break;
          }
          case "mode": {
            // Binary choice reuses the existing yes_no extractor — "yes"
            // means in-person OPD, "no" means video Teleconsult. Keeps
            // this on-budget (no new backend extractor field needed).
            const r = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (r.value === "yes") {
              setSlots((s) => ({ ...s, mode: "opd" }));
              advance("specialty", "ack-mode", { value: "OPD" });
            } else if (r.value === "no") {
              setSlots((s) => ({ ...s, mode: "teleconsult" }));
              advance("specialty", "ack-mode", { value: "video consultation" });
            } else {
              retry("retry-mode");
            }
            break;
          }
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
            // OPD goes to session_pick (token queue); Teleconsult keeps
            // the existing date → slot_pick path.
            const goNext = (doctorId: string, doctorName: string) => {
              if (slots.mode === "opd") {
                advance("session_pick", "ack-doctor", { value: doctorName });
                void fetchSessions(doctorId);
              } else {
                advance("date", "ack-doctor", { value: doctorName });
                // M19.6 — kick off the available-dates fetch so the
                // date-step UI can render valid days when it mounts.
                void fetchAvailableDates(doctorId);
              }
            };
            // First try yes/no — quickest path.
            const yn = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (yn.value === "yes") {
              const picked = doctorCandidates[candidateIndex];
              if (picked) {
                setSlots((s) => ({ ...s, doctor: picked }));
                goNext(picked.id, picked.full_name);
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
                goNext(doctorCandidates[i].id, doctorCandidates[i].full_name);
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
                advance("phone", "ack-slot", { value: picked.start_time });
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
                advance("phone", "ack-slot", { value: slotCandidates[i].start_time });
                break;
              }
            }
            retry("retry-slot");
            break;
          }
          case "session_pick": {
            // OPD counterpart of slot_pick — picks an opd_session (token
            // queue) instead of a clock-time slot.
            const yn = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (yn.value === "yes") {
              const picked = sessionCandidates[candidateIndex];
              if (picked) {
                setSlots((s) => ({ ...s, session: picked }));
                advance("phone", "ack-session", { value: `${picked.session_date} ${picked.start_time}` });
              }
              break;
            }
            if (yn.value === "no") {
              cycleCandidate(1);
              sideStep("next-session");
              break;
            }
            const idx = await ariaApi.bookingExtract({
              field: "index",
              text,
              locale: opts.locale,
              candidates: sessionCandidates.map((s) => s.start_time),
            });
            if (idx.value === "+1") { cycleCandidate(1); sideStep("next-session"); break; }
            if (idx.value === "-1") { cycleCandidate(-1); sideStep("prev-session"); break; }
            if (idx.value !== null) {
              const i = parseInt(idx.value, 10);
              if (Number.isFinite(i) && sessionCandidates[i]) {
                setCandidateIndex(i);
                setSlots((s) => ({ ...s, session: sessionCandidates[i] }));
                advance("phone", "ack-session", { value: `${sessionCandidates[i].session_date} ${sessionCandidates[i].start_time}` });
                break;
              }
            }
            retry("retry-session");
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
              const phone = pendingPhone;
              setSlots((s) => ({ ...s, phone }));
              setPendingPhone(null);
              // Phase 3 — fire the OTP send best-effort (dev OTP is always
              // "1234"; a transient SMS failure shouldn't strand the
              // patient on a dead step since the code may still arrive).
              try { await authApi.sendOtp(phone); } catch { /* best-effort */ }
              advance("otp_verify", "ack-phone", { value: phone });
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
          case "otp_verify": {
            const r = await ariaApi.bookingExtract({ field: "otp", text, locale: opts.locale });
            if (!r.value || !slots.phone) {
              retry("retry-otp");
              break;
            }
            try {
              const res = await appointmentsApi.identify(slots.phone, r.value);
              if (!res.verified) {
                retry("retry-otp");
                break;
              }
              if (res.patients.length === 0) {
                advance("name", "ack-otp");
              } else if (res.patients.length === 1) {
                setPatientCandidates(res.patients);
                advance("patient_confirm", "ack-otp", { value: res.patients[0].name });
              } else {
                setPatientCandidates(res.patients);
                advance("patient_pick", "ack-otp");
              }
            } catch {
              retry("retry-otp");
            }
            break;
          }
          case "patient_confirm": {
            const r = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            const candidate = patientCandidates[0];
            if (r.value === "yes" && candidate) {
              setSlots((s) => ({ ...s, patientId: candidate.id, name: candidate.name }));
              advance("complaint", "ack-patient", { value: candidate.name });
            } else if (r.value === "no") {
              // Not this person — must be a new family member under the
              // same (already-verified) phone.
              advance("name", "ack-patient");
            } else {
              retry("retry-yesno");
            }
            break;
          }
          case "patient_pick": {
            const yn = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (yn.value === "yes") {
              const picked = patientCandidates[candidateIndex];
              if (picked) {
                setSlots((s) => ({ ...s, patientId: picked.id, name: picked.name }));
                advance("complaint", "ack-patient", { value: picked.name });
              }
              break;
            }
            if (yn.value === "no") {
              cycleCandidate(1);
              sideStep("next-patient");
              break;
            }
            const idx = await ariaApi.bookingExtract({
              field: "index",
              text,
              locale: opts.locale,
              candidates: patientCandidates.map((p) => p.name),
            });
            if (idx.value === "+1") { cycleCandidate(1); sideStep("next-patient"); break; }
            if (idx.value === "-1") { cycleCandidate(-1); sideStep("prev-patient"); break; }
            if (idx.value !== null) {
              const i = parseInt(idx.value, 10);
              if (Number.isFinite(i) && patientCandidates[i]) {
                setCandidateIndex(i);
                setSlots((s) => ({ ...s, patientId: patientCandidates[i].id, name: patientCandidates[i].name }));
                advance("complaint", "ack-patient", { value: patientCandidates[i].name });
                break;
              }
            }
            retry("retry-patient");
            break;
          }
          case "name": {
            const r = await ariaApi.bookingExtract({ field: "name", text, locale: opts.locale });
            if (r.value) {
              setSlots((s) => ({ ...s, name: r.value, patientId: null }));
              advance("complaint", "ack-name", { value: r.value });
            } else {
              retry("retry-name");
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
              // Defensive: every slot must be present before we POST —
              // OPD needs a session, Teleconsult needs a slot.
              const targetReady = slots.mode === "opd" ? Boolean(slots.session) : Boolean(slots.slot);
              if (!slots.doctor || !slots.mode || !targetReady || !slots.name || !slots.phone || !slots.complaint) {
                retry("retry-yesno");
                break;
              }
              setStep("booking");
              setIsBooking(true);
              try {
                const res = await ariaApi.bookingConfirm({
                  doctor_id: slots.doctor.id,
                  appt_type: slots.mode,
                  ...(slots.mode === "opd"
                    ? { session_id: slots.session!.id }
                    : { slot_id: slots.slot!.id }),
                  // Phase 3 — voice always OTP-verifies the phone before
                  // reaching this step. Exactly one of patient_id (picked
                  // from the roster) / patient_name (new family member).
                  appt_source: "voice",
                  ...(slots.patientId
                    ? { patient_id: slots.patientId }
                    : { patient_name: slots.name! }),
                  patient_phone: slots.phone,
                  chief_complaint: slots.complaint,
                  language: opts.locale,
                  // Phase 1 fix — the real captured consent, not a
                  // hardcoded `true`. `confirm` can only be reached after
                  // the `consent` step set this, but re-assert defensively.
                  consent_given: consentGiven,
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
                  appointment_id: undefined,
                  message,
                  booking_reference: undefined,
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
      step, slots, consentGiven, doctorCandidates, slotCandidates, sessionCandidates,
      patientCandidates, candidateIndex,
      pendingPhone, advance, retry, sideStep, cycleCandidate, opts.locale, start,
      fetchAvailableDates, fetchSessions,
    ],
  );

  // ── M19.6 — Tap-to-pick paths ────────────────────────────────────────
  // Bypass the STT + extractor round-trip when the patient taps a card
  // / chip on the panel. Each path mirrors the corresponding voice
  // success branch — same state mutations, same ack feedback — so the
  // patient can fluidly mix voice and tap without the state machine
  // noticing the difference.

  const pickConsent = useCallback(
    (accepted: boolean) => {
      if (step !== "consent") return;
      if (accepted) {
        setConsentGiven(true);
        advance("mode", "ack-consent");
      } else {
        setConsentGiven(false);
        feedbackIdRef.current += 1;
        setFeedback({ messageKey: "declined", tone: "warn", id: feedbackIdRef.current });
        setStep("idle");
      }
    },
    [step, advance],
  );

  const pickMode = useCallback(
    async (mode: ConsultMode) => {
      if (step !== "mode") return;
      setSlots((s) => ({ ...s, mode }));
      advance("specialty", "ack-mode", { value: mode === "opd" ? "OPD" : "video consultation" });
    },
    [step, advance],
  );

  const pickDoctor = useCallback(
    async (index: number) => {
      const picked = doctorCandidates[index];
      if (!picked || step !== "doctor_pick") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, doctor: picked }));
      if (slots.mode === "opd") {
        advance("session_pick", "ack-doctor", { value: picked.full_name });
        void fetchSessions(picked.id);
      } else {
        advance("date", "ack-doctor", { value: picked.full_name });
        void fetchAvailableDates(picked.id);
      }
    },
    [doctorCandidates, step, slots.mode, advance, fetchAvailableDates, fetchSessions],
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
      advance("phone", "ack-slot", { value: picked.start_time });
    },
    [slotCandidates, step, advance],
  );

  const pickSession = useCallback(
    (index: number) => {
      const picked = sessionCandidates[index];
      if (!picked || step !== "session_pick") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, session: picked }));
      advance("phone", "ack-session", { value: `${picked.session_date} ${picked.start_time}` });
    },
    [sessionCandidates, step, advance],
  );

  const pickPatient = useCallback(
    (index: number) => {
      const picked = patientCandidates[index];
      if (!picked || step !== "patient_pick") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, patientId: picked.id, name: picked.name }));
      advance("complaint", "ack-patient", { value: picked.name });
    },
    [patientCandidates, step, advance],
  );

  return {
    step,
    slots,
    consentGiven,
    doctorCandidates,
    slotCandidates,
    sessionCandidates,
    patientCandidates,
    availableDates,
    isLoadingDates,
    isLoadingSessions,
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
    pickConsent,
    pickMode,
    pickSession,
    pickPatient,
  };
}
