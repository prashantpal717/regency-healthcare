"use client";

/**
 * useVoiceBooking — voice-first appointment booking, LLM-driven for the
 * "what do you want" part, deterministic everywhere it matters.
 *
 * Phase 5 rewrite (2026-07): live testing of the original one-field-per-turn
 * wizard ("step 1, step 2, step 3") surfaced a real complaint — a patient
 * saying "I need a cardiologist in Kanpur between 9 and 10 tomorrow" only
 * ever got the ONE field the current step happened to be listening for.
 * The `mode` → `specialty` → `city` → `doctor_pick` → `date`/`slot_pick`/
 * `session_pick` chain is now a single flexible ``gathering`` step: every
 * utterance goes through `POST /api/aria/booking/converse`, one GPT-5-nano
 * call (with a deterministic offline fallback) that pulls whatever the
 * sentence volunteers at once. The LLM's job stops at extraction — doctor
 * search and time-window matching against real availability are
 * deterministic backend queries (`aria_service.converse_for_aria`,
 * `booking_agent.resolve_time_preference`), never a model guess, and the
 * booking still only fires on the same explicit read-back "yes" at
 * `confirm` as before. Tapping a doctor card / date chip / slot chip still
 * works exactly as it did pre-Phase-5 and NEVER calls the LLM — taps are
 * already unambiguous, so they resolve locally against whatever candidate
 * list the last voice turn (or `greeting_repeat`) fetched.
 *
 * Steps
 * -----
 * ``consent`` → ``phone`` → ``phone_confirm`` → ``otp_verify`` →
 * (roster empty: ``name`` | roster of 1: ``patient_confirm`` |
 * roster of many: ``patient_pick``) →
 * (has booking history: ``greeting_repeat`` | else straight to) →
 * ``gathering`` → ``complaint`` → ``confirm`` → ``booking`` → ``done``.
 *
 * Identity moved BEFORE booking details (it used to be near the end) —
 * this mirrors how a human receptionist actually opens a call ("can I get
 * your number first?") and is what makes `greeting_repeat` ("book with
 * Dr. Gupta again?") possible at all once the patient is recognised.
 *
 * Phase 1 fix (2026-07): ``consent`` used to not exist at all — the
 * machine fired every booking with ``consent_given: true`` hardcoded,
 * regardless of what the patient actually said. It's now a real first
 * step gated on a spoken "yes"/"haan", and the captured value (not a
 * constant) is what ships on `bookingConfirm`.
 *
 * Phase 3 fix (2026-07): identity used to be free-text name + phone with
 * zero verification — anyone could book under any number. `phone` is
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
 * but not voice-only. That manual form is completely untouched by this
 * rewrite and remains available at any point via that same escape hatch.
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
  type AriaBookingConverseNeed,
  type AriaPatientHistoryResponse,
  type VoiceBookingField,
  type PatientRosterEntry,
} from "@/lib/api";

export type ConsultMode = "opd" | "teleconsult";

/** State machine cursor. Linear, but with retry-in-place semantics.
 *  `gathering` covers what used to be 6 separate steps (mode/specialty/
 *  city/doctor_pick/date-or-session_pick/slot_pick) — see `gatheringNeed`
 *  for which sub-question is currently open. */
export type VoiceBookingStep =
  | "idle"
  | "consent"
  | "phone"
  | "phone_confirm"
  | "otp_verify"
  | "patient_confirm"
  | "patient_pick"
  | "name"
  | "greeting_repeat"
  | "gathering"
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
  // Identity. `phone` is OTP-verified before `bookingConfirm` ever fires
  // (see `otp_verify`). `patientId` is set when the patient picked an
  // existing family member from their phone's roster; `name` covers both
  // that case (for read-back) and the "new patient" case.
  name: string | null;
  phone: string | null;
  patientId: string | null;
  complaint: string | null;
}

/** Structured feedback emitted after each turn. The panel maps
 *  ``messageKey`` to an i18n string and speaks it via TTS — EXCEPT
 *  ``gathering-reply``, whose text comes verbatim from `vars.text` (the
 *  LLM/offline-fallback's own localized acknowledgement, not a static
 *  template — see `runGatheringTurn`). The bump counter ``id`` makes the
 *  panel's "speak this" effect trigger even when the message text doesn't
 *  change. */
export type VoiceFeedbackKey =
  | "ack-consent" | "ack-mode" | "ack-specialty" | "ack-city"
  | "ack-doctor" | "ack-date" | "ack-slot" | "ack-session"
  | "ack-name" | "ack-phone" | "ack-phone-redo" | "ack-complaint"
  | "ack-otp" | "ack-patient" | "ack-greeting-yes" | "ack-greeting-no"
  | "gathering-reply"
  | "next-doctor" | "prev-doctor" | "next-slot" | "prev-slot"
  | "next-session" | "prev-session" | "next-patient" | "prev-patient"
  | "restarted" | "declined"
  | "retry-consent" | "retry-doctor" | "retry-date" | "retry-slot" | "retry-session"
  | "retry-name" | "retry-phone" | "retry-yesno" | "retry-complaint"
  | "retry-otp" | "retry-patient" | "retry-greeting" | "retry-gathering"
  | "no-doctors" | "no-slots" | "no-sessions";

export interface VoiceBookingFeedback {
  /** Key into ``t.aria.booking.voice.{ack|retry}`` — panel does the i18n.
   *  ``gathering-reply`` is special-cased by the panel to speak
   *  ``vars.text`` directly instead of a lookup. */
  messageKey: VoiceFeedbackKey;
  /** Substitution variables (e.g. ``{value: "Cardiology"}``), or the raw
   *  text to speak for ``gathering-reply``. */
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
  /** Calendar projection for the currently-picked doctor (Teleconsult
   *  tap path). Only days within the next 14 with at least one bookable
   *  slot are returned (sorted chronologically). */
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
  /** Phase 5 — which sub-question `gathering` currently needs an answer
   *  to. `null` outside the `gathering` step. */
  gatheringNeed: AriaBookingConverseNeed | null;
  /** Closest alternatives when a stated time preference didn't match
   *  anything (`gatheringNeed === "no_match"`) — a session or slot list
   *  depending on `slots.mode`, tappable via `pickAlternative`. */
  alternativeOptions: (AriaOpdSession | AriaBookingSlot)[];
  /** Set once identity resolves, when the patient has prior booking
   *  history — powers `greeting_repeat`. `null` for first-time callers. */
  greetingHistory: AriaPatientHistoryResponse | null;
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
  /** Tap-to-pick paths bypass the STT + extractor/LLM round-trip entirely
   *  — they resolve locally against whatever candidate list is already
   *  loaded. Voice still works in parallel via ``submitVoice``. */
  pickDoctor: (index: number) => void;
  pickDate:   (isoDate: string) => Promise<void>;
  pickSlot:   (index: number) => void;
  /** Tap-to-pick for the consent step (accept / decline buttons). */
  pickConsent: (accepted: boolean) => void;
  /** Tap-to-pick for the `gathering` mode sub-step (In-person / Video buttons). */
  pickMode: (mode: ConsultMode) => void;
  /** Tap-to-pick a specialty chip (M20). Deterministic — resolves via
   *  `/aria/booking/search` once city is also known, never the LLM. */
  pickSpecialty: (name: string) => void;
  /** Tap-to-pick a city chip (M20) — counterpart of `pickSpecialty`. */
  pickCity: (name: string) => void;
  /** Tap-to-pick for an OPD session chip. */
  pickSession: (index: number) => void;
  /** Tap-to-pick for a roster entry at `patient_pick`. */
  pickPatient: (index: number) => void;
  /** Tap-to-pick one of the closest alternatives when a time preference
   *  didn't match (`gatheringNeed === "no_match"`). */
  pickAlternative: (index: number) => void;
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
  const [availableDates, setAvailableDates] = useState<AriaBookingAvailableDate[]>([]);
  const [isLoadingDates, setIsLoadingDates] = useState(false);
  const [isLoadingSessions, setIsLoadingSessions] = useState(false);
  const [candidateIndex, setCandidateIndex] = useState(0);
  const [feedback, setFeedback] = useState<VoiceBookingFeedback | null>(null);
  const [failures, setFailures] = useState(0);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isBooking, setIsBooking] = useState(false);
  const [bookingResult, setBookingResult] = useState<AriaBookingResponse | null>(null);
  const [gatheringNeed, setGatheringNeed] = useState<AriaBookingConverseNeed | null>(null);
  const [alternativeOptions, setAlternativeOptions] = useState<(AriaOpdSession | AriaBookingSlot)[]>([]);
  const [greetingHistory, setGreetingHistory] = useState<AriaPatientHistoryResponse | null>(null);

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
   *  to do. */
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
    setGatheringNeed(null);
    setAlternativeOptions([]);
    setGreetingHistory(null);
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
    setGatheringNeed(null);
    setAlternativeOptions([]);
  }, []);

  /** Fetch the calendar projection for a doctor (Teleconsult tap path). */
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
   *  sessions (token queue) instead of clock-time slots. */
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
        step === "gathering" && gatheringNeed === "doctor_confirm" ? doctorCandidates
        : step === "gathering" && gatheringNeed === "time" && slots.mode === "teleconsult" ? slotCandidates
        : step === "gathering" && gatheringNeed === "time" && slots.mode === "opd" ? sessionCandidates
        : step === "patient_pick" ? patientCandidates
        : [];
      if (list.length === 0) return;
      setCandidateIndex((i) => ((i + delta) % list.length + list.length) % list.length);
    },
    [step, gatheringNeed, slots.mode, doctorCandidates, slotCandidates, sessionCandidates, patientCandidates],
  );

  /** Once a time preference resolves (session or slot picked, whether by
   *  voice/LLM or by tap), decide the next step exactly like the backend
   *  precedence does: complaint if not yet known, else straight to the
   *  read-back confirm. */
  const afterTimeResolved = useCallback(
    (ackKey: VoiceFeedbackKey, vars?: Record<string, string>) => {
      setGatheringNeed(null);
      setAlternativeOptions([]);
      if (slots.complaint) {
        advance("confirm", ackKey, vars);
      } else {
        advance("complaint", ackKey, vars);
      }
    },
    [slots.complaint, advance],
  );

  /** Once identity resolves (new name, or an existing/confirmed roster
   *  pick), decide whether to offer `greeting_repeat` (patient has prior
   *  booking history) or go straight to `gathering`. */
  const proceedAfterIdentity = useCallback(
    async (patientId: string | null, displayName: string) => {
      if (patientId) {
        try {
          const hist = await ariaApi.bookingHistory(patientId);
          if (hist.has_last_doctor) {
            setGreetingHistory(hist);
            advance("greeting_repeat", "ack-patient", { value: displayName });
            return;
          }
        } catch {
          /* soft-fail — fall through to gathering, voice flow still works */
        }
      }
      setGatheringNeed("mode");
      advance("gathering", "ack-patient", { value: displayName });
    },
    [advance],
  );

  /** The one LLM-driven turn — replaces the old one-field-per-turn
   *  extractors for mode/specialty/city/doctor/time. Never decides
   *  whether to book; only ever narrows what's still missing
   *  (`gatheringNeed`) or resolves a match, exactly mirroring
   *  `aria_service.converse_for_aria`'s deterministic precedence. */
  const runGatheringTurn = useCallback(
    async (text: string) => {
      const r = await ariaApi.bookingConverse({
        text,
        locale: opts.locale,
        state: {
          mode: slots.mode,
          specialty: slots.specialty,
          city: slots.city,
          doctor_id: slots.doctor?.id ?? null,
          doctor_name: slots.doctor?.full_name ?? null,
          date: slots.date,
          start_time: null,
          end_time: null,
          complaint: null,
        },
      });

      setSlots((s) => ({
        ...s,
        mode: (r.updated_slots.mode as ConsultMode | null | undefined) ?? s.mode,
        specialty: r.updated_slots.specialty ?? s.specialty,
        city: r.updated_slots.city ?? s.city,
        date: r.updated_slots.date ?? s.date,
      }));

      if (r.doctor_options.length > 0) {
        setDoctorCandidates(r.doctor_options);
        const auto = r.updated_slots.doctor_id
          ? r.doctor_options.find((d) => d.id === r.updated_slots.doctor_id)
          : undefined;
        if (auto) {
          setSlots((s) => ({ ...s, doctor: auto }));
          if (r.updated_slots.mode === "opd") void fetchSessions(auto.id);
          else if (r.updated_slots.mode === "teleconsult") void fetchAvailableDates(auto.id);
        }
      }
      if (r.session_options.length > 0) {
        setSessionCandidates(r.session_options);
        if (r.matched_target) setSlots((s) => ({ ...s, session: r.session_options[0] }));
      }
      if (r.slot_options.length > 0) {
        setSlotCandidates(r.slot_options);
        if (r.matched_target) setSlots((s) => ({ ...s, slot: r.slot_options[0] }));
      }
      setAlternativeOptions(r.alternatives);
      setCandidateIndex(0);

      feedbackIdRef.current += 1;
      setFeedback({
        messageKey: "gathering-reply",
        vars: { text: r.reply_text },
        tone: r.need === "no_match" ? "warn" : "ok",
        id: feedbackIdRef.current,
      });

      if (r.need === "complaint") {
        setGatheringNeed(null);
        setStep("complaint");
        setFailures(0);
      } else if (r.need === "ready_to_confirm") {
        setGatheringNeed(null);
        setStep("confirm");
        setFailures(0);
      } else {
        setGatheringNeed(r.need);
        setStep("gathering");
        setFailures(0);
      }
    },
    [slots.mode, slots.specialty, slots.city, slots.doctor, slots.date, opts.locale, fetchSessions, fetchAvailableDates],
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
              advance("phone", "ack-consent");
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
          case "phone": {
            const r = await ariaApi.bookingExtract({ field: "phone", text, locale: opts.locale });
            if (r.value) {
              setPendingPhone(r.value);
              // Also set it (tentatively) on `slots` so the `phone_confirm`
              // prompt's readback ("I heard {phone}") has something to
              // show — it was previously reading `slots.phone`, which
              // stayed null until "yes" confirmed it, so the readback
              // rendered as "I heard ." until the confirm branch below
              // fixes it up (or clears it on "no").
              setSlots((s) => ({ ...s, phone: r.value }));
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
              // Fire the OTP send best-effort (dev OTP is always "1234"; a
              // transient SMS failure shouldn't strand the patient on a
              // dead step since the code may still arrive).
              try { await authApi.sendOtp(phone); } catch { /* best-effort */ }
              advance("otp_verify", "ack-phone", { value: phone });
            } else if (r.value === "no") {
              // User says the number is wrong — go back a step.
              setPendingPhone(null);
              setSlots((s) => ({ ...s, phone: null }));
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
              void proceedAfterIdentity(candidate.id, candidate.name);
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
                void proceedAfterIdentity(picked.id, picked.name);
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
                void proceedAfterIdentity(patientCandidates[i].id, patientCandidates[i].name);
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
              void proceedAfterIdentity(null, r.value);
            } else {
              retry("retry-name");
            }
            break;
          }
          case "greeting_repeat": {
            const r = await ariaApi.bookingExtract({ field: "yes_no", text, locale: opts.locale });
            if (r.value === "yes" && greetingHistory?.has_last_doctor) {
              const doctor: AriaBookingDoctor | null =
                greetingHistory.last_doctor_id && greetingHistory.last_doctor_name
                  ? {
                      id: greetingHistory.last_doctor_id,
                      full_name: greetingHistory.last_doctor_name,
                      specialty: greetingHistory.last_specialty ?? "",
                      hospital: "",
                      city: greetingHistory.last_city ?? "",
                      consultation_fee: 0,
                      rating: 0,
                      languages: [],
                    }
                  : null;
              setSlots((s) => ({
                ...s,
                mode: greetingHistory.last_mode ?? s.mode,
                specialty: greetingHistory.last_specialty ?? s.specialty,
                city: greetingHistory.last_city ?? s.city,
                doctor,
              }));
              setGatheringNeed("time");
              setStep("gathering");
              setFailures(0);
              setCandidateIndex(0);
              feedbackIdRef.current += 1;
              setFeedback({
                messageKey: "ack-greeting-yes",
                vars: { value: greetingHistory.last_doctor_name ?? "" },
                tone: "ok",
                id: feedbackIdRef.current,
              });
              if (doctor) {
                if (greetingHistory.last_mode === "opd") void fetchSessions(doctor.id);
                else void fetchAvailableDates(doctor.id);
              }
            } else if (r.value === "no") {
              setGatheringNeed("mode");
              advance("gathering", "ack-greeting-no");
            } else {
              retry("retry-greeting");
            }
            break;
          }
          case "gathering": {
            try {
              await runGatheringTurn(text);
            } catch {
              retry("retry-gathering");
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
              // Guard against double-submit: if we're already in the
              // booking transition (e.g. the patient said "yes" twice
              // quickly), don't fire another bookingConfirm.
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
                  // Voice always OTP-verifies the phone before reaching
                  // this step. Exactly one of patient_id (picked from the
                  // roster) / patient_name (new family member).
                  appt_source: "voice",
                  ...(slots.patientId
                    ? { patient_id: slots.patientId }
                    : { patient_name: slots.name! }),
                  patient_phone: slots.phone,
                  chief_complaint: slots.complaint,
                  language: opts.locale,
                  // Phase 1 fix — the real captured consent, not a
                  // hardcoded `true`.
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
              // Bail — restart from the top.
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
      step, slots, consentGiven, patientCandidates, candidateIndex,
      pendingPhone, greetingHistory, advance, retry, sideStep, cycleCandidate,
      opts.locale, start, proceedAfterIdentity, runGatheringTurn,
      fetchAvailableDates, fetchSessions, isBooking,
    ],
  );

  // ── Tap-to-pick paths ──────────────────────────────────────────────
  // Bypass the STT + extractor/LLM round-trip when the patient taps a
  // card / chip on the panel. Each path resolves locally against
  // whatever candidate list is already loaded — never calls
  // `/booking/converse`, since a tap is already unambiguous.

  const pickConsent = useCallback(
    (accepted: boolean) => {
      if (step !== "consent") return;
      if (accepted) {
        setConsentGiven(true);
        advance("phone", "ack-consent");
      } else {
        setConsentGiven(false);
        feedbackIdRef.current += 1;
        setFeedback({ messageKey: "declined", tone: "warn", id: feedbackIdRef.current });
        setStep("idle");
      }
    },
    [step, advance],
  );

  /** Deterministic doctor search for the tap path — the same
   *  `/aria/booking/search` the manual form uses, never the LLM. Runs once
   *  both specialty and city are known via chips; loads the doctor card
   *  grid (`doctor_confirm`) or emits `no-doctors` so the patient can
   *  re-pick a different combination. */
  const searchDoctorsByTap = useCallback(
    async (specialty: string, city: string) => {
      setIsProcessing(true);
      try {
        const res = await ariaApi.bookingSearch({ specialty, city });
        if (res.doctors.length === 0) {
          retry("no-doctors");
          return;
        }
        setDoctorCandidates(res.doctors);
        setCandidateIndex(0);
        setGatheringNeed("doctor_confirm");
      } catch {
        retry("no-doctors");
      } finally {
        setIsProcessing(false);
      }
    },
    [retry],
  );

  const pickSpecialty = useCallback(
    (name: string) => {
      if (step !== "gathering" || gatheringNeed !== "specialty") return;
      setSlots((s) => ({ ...s, specialty: name }));
      setFailures(0);
      feedbackIdRef.current += 1;
      setFeedback({ messageKey: "ack-specialty", vars: { value: name }, tone: "ok", id: feedbackIdRef.current });
      if (slots.city) void searchDoctorsByTap(name, slots.city);
      else setGatheringNeed("city");
    },
    [step, gatheringNeed, slots.city, searchDoctorsByTap],
  );

  const pickCity = useCallback(
    (name: string) => {
      if (step !== "gathering" || gatheringNeed !== "city") return;
      setSlots((s) => ({ ...s, city: name }));
      setFailures(0);
      feedbackIdRef.current += 1;
      setFeedback({ messageKey: "ack-city", vars: { value: name }, tone: "ok", id: feedbackIdRef.current });
      if (slots.specialty) void searchDoctorsByTap(slots.specialty, name);
      else setGatheringNeed("specialty");
    },
    [step, gatheringNeed, slots.specialty, searchDoctorsByTap],
  );

  const pickMode = useCallback(
    (mode: ConsultMode) => {
      if (step !== "gathering" || gatheringNeed !== "mode") return;
      setSlots((s) => ({ ...s, mode }));
      setGatheringNeed("specialty");
      setCandidateIndex(0);
      feedbackIdRef.current += 1;
      setFeedback({
        messageKey: "ack-mode",
        vars: { value: mode === "opd" ? "OPD" : "video consultation" },
        tone: "ok",
        id: feedbackIdRef.current,
      });
    },
    [step, gatheringNeed],
  );

  const pickDoctor = useCallback(
    (index: number) => {
      const picked = doctorCandidates[index];
      if (!picked || step !== "gathering" || gatheringNeed !== "doctor_confirm") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, doctor: picked }));
      setGatheringNeed("time");
      feedbackIdRef.current += 1;
      setFeedback({ messageKey: "ack-doctor", vars: { value: picked.full_name }, tone: "ok", id: feedbackIdRef.current });
      if (slots.mode === "opd") void fetchSessions(picked.id);
      else void fetchAvailableDates(picked.id);
    },
    [doctorCandidates, step, gatheringNeed, slots.mode, fetchSessions, fetchAvailableDates],
  );

  const pickDate = useCallback(
    async (isoDate: string) => {
      if (step !== "gathering" || gatheringNeed !== "time" || slots.mode !== "teleconsult") return;
      const doc = slots.doctor;
      if (!doc) return;
      setSlots((s) => ({ ...s, date: isoDate }));
      setIsProcessing(true);
      try {
        const res = await ariaApi.bookingSlots(doc.id, isoDate);
        if (res.slots.length === 0) {
          retry("no-slots");
        } else {
          setSlotCandidates(res.slots);
          setCandidateIndex(0);
          feedbackIdRef.current += 1;
          setFeedback({ messageKey: "ack-date", vars: { value: isoDate }, tone: "ok", id: feedbackIdRef.current });
        }
      } catch {
        retry("no-slots");
      } finally {
        setIsProcessing(false);
      }
    },
    [step, gatheringNeed, slots.mode, slots.doctor, retry],
  );

  const pickSlot = useCallback(
    (index: number) => {
      const picked = slotCandidates[index];
      if (!picked || step !== "gathering" || gatheringNeed !== "time") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, slot: picked }));
      afterTimeResolved("ack-slot", { value: picked.start_time });
    },
    [slotCandidates, step, gatheringNeed, afterTimeResolved],
  );

  const pickSession = useCallback(
    (index: number) => {
      const picked = sessionCandidates[index];
      if (!picked || step !== "gathering" || gatheringNeed !== "time") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, session: picked }));
      afterTimeResolved("ack-session", { value: `${picked.session_date} ${picked.start_time}` });
    },
    [sessionCandidates, step, gatheringNeed, afterTimeResolved],
  );

  const pickAlternative = useCallback(
    (index: number) => {
      const picked = alternativeOptions[index];
      if (!picked || step !== "gathering" || gatheringNeed !== "no_match") return;
      if (slots.mode === "opd") {
        setSlots((s) => ({ ...s, session: picked as AriaOpdSession }));
        afterTimeResolved("ack-session", { value: `${(picked as AriaOpdSession).session_date} ${(picked as AriaOpdSession).start_time}` });
      } else {
        setSlots((s) => ({ ...s, slot: picked as AriaBookingSlot }));
        afterTimeResolved("ack-slot", { value: (picked as AriaBookingSlot).start_time });
      }
    },
    [alternativeOptions, step, gatheringNeed, slots.mode, afterTimeResolved],
  );

  const pickPatient = useCallback(
    (index: number) => {
      const picked = patientCandidates[index];
      if (!picked || step !== "patient_pick") return;
      setCandidateIndex(index);
      setSlots((s) => ({ ...s, patientId: picked.id, name: picked.name }));
      void proceedAfterIdentity(picked.id, picked.name);
    },
    [patientCandidates, step, proceedAfterIdentity],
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
    gatheringNeed,
    alternativeOptions,
    greetingHistory,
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
    pickSpecialty,
    pickCity,
    pickSession,
    pickPatient,
    pickAlternative,
  };
}
