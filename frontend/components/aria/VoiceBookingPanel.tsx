"use client";

/**
 * VoiceBookingPanel — voice-only conversational booking UI.
 *
 * Renders a compact card with:
 *   - The current voice prompt (also spoken via TTS by the parent).
 *   - A big push-to-talk mic button.
 *   - The live STT transcript while the patient speaks.
 *   - A filled-slots summary on the left, ✓ for what's done.
 *   - A "Cancel" and "Use the form instead" escape hatch.
 *
 * The component is intentionally state-light — all of the state machine
 * logic lives in :func:`useVoiceBooking`. This component is the
 * rendering + speech-recognition shell that drives it.
 *
 * After 3 consecutive failures on the current step,
 * ``onSwitchToForm`` is exposed prominently (with a banner) so the
 * patient can fall back to the manual ``<BookingFlow>``.
 */

import { useCallback, useEffect, useRef } from "react";
import {
  Mic, MicOff, Sparkles, X, FormInput, Loader2, CheckCircle2,
  XCircle, ChevronRight, RotateCcw, Stethoscope, Calendar, Clock,
  Star, Building2, Shield, Check, Hospital, Video, Ticket, History,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAriaVoice } from "./useAriaVoice";
import { useVoiceBooking } from "./useVoiceBooking";
import { cn } from "@/lib/utils";
import type { AriaOpdSession, AriaBookingSlot } from "@/lib/api";

interface VoiceBookingPanelProps {
  language: "en" | "hi";
  /** Called when the patient cancels. Parent should close the panel. */
  onCancel: () => void;
  /** Called when the patient asks to fall back to the manual form. */
  onSwitchToForm: () => void;
  /** Called once the booking succeeds — parent should drop a confirmation
   *  bubble into the chat history. */
  onBooked: (refMessage: string) => void;
  /** Called by the parent whenever Aria should speak a prompt. The
   *  parent owns the TTS engine since other Aria messages also use it.
   *  Phase 3 — `onEnded` fires once that utterance finishes (or
   *  immediately, if the user has muted audio and nothing will play),
   *  so this panel can auto-restart the mic hands-free instead of
   *  waiting for a tap. */
  onSpeak: (text: string, onEnded?: () => void) => void;
}

/** Substitutes ``{key}`` placeholders inside a prompt template. */
function fill(tpl: string, vars: Record<string, string | number>): string {
  return tpl.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

export function VoiceBookingPanel({
  language, onCancel, onSwitchToForm, onBooked, onSpeak,
}: VoiceBookingPanelProps) {
  const { t } = useI18n();
  const b = t.aria.booking;
  const v = t.aria.booking.voice;

  const machine = useVoiceBooking({ locale: language });

  // ── Voice plumbing ─────────────────────────────────────────────────
  // The panel owns its own `useAriaVoice` instance because we want the
  // voice booking to be insulated from the main chat's mic state — e.g.
  // a TTS playback for an Aria chat reply should never accidentally
  // also speak our prompt.
  const voice = useAriaVoice({
    language,
    onTranscriptComplete: async (text) => {
      // Stop here if the machine is mid-process — the next user turn
      // shouldn't queue if the last one is still being extracted.
      if (machine.isProcessing) return;
      await machine.submitVoice(text);
    },
  });

  /** Auto-restart the mic once Aria finishes speaking, unless the flow
   *  has hit the fallback threshold (in which case looping the mic serves
   *  no one — the fallback banner is the right next step) or reached a
   *  terminal step. A manual mic tap still works throughout; this only
   *  removes the *need* to tap. */
  const restartListeningIfHandsFree = useCallback(() => {
    if (machine.needsFallback) return;
    if (machine.step === "booking" || machine.step === "done" || machine.step === "failed") return;
    if (machine.isProcessing || voice.isListening) return;
    voice.startListening();
  }, [machine.needsFallback, machine.step, machine.isProcessing, voice]);

  /** Start a session on mount. Flush any queued TTS on unmount so
   *  closing the panel mid-flow doesn't leave Aria still talking
   *  in the background. */
  useEffect(() => {
    machine.start();
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // M19.1 — Speak whenever feedback bumps (ack / retry / sideStep),
  // and speak the next prompt whenever the step OR candidateIndex
  // changes. Previously this effect only fired on step change AND only
  // emitted the step prompt — retries were silent, candidate cycles
  // ("next doctor") were silent, and "no slots on that day" hung the
  // panel.
  const lastFeedbackIdRef = useRef<number>(-1);
  const lastStepKeyRef = useRef<string>("");

  useEffect(() => {
    // Phase 3 hands-free: whichever `onSpeak` call is the LAST one to
    // fire this pass gets the auto-restart callback — restarting after
    // an ack that's immediately followed by a step prompt would start
    // listening while Aria is still about to speak again.
    //
    // Phase 5 — `gathering` covers 6 old steps' worth of ground in one
    // step value, so `gatheringNeed` (+ candidateIndex, for cycling
    // through doctor/slot/session candidates) has to be part of the key
    // too, or a needs-change mid-`gathering` would never re-trigger the
    // "speak the next prompt" branch below.
    const stepKey = machine.step === "gathering"
      ? `gathering:${machine.gatheringNeed}:${machine.candidateIndex}`
      : `${machine.step}:${machine.candidateIndex}`;
    const stepChanged = stepKey !== lastStepKeyRef.current;
    const isTerminal = machine.step === "booking" || machine.step === "done" || machine.step === "failed";
    const willSpeakPrompt = stepChanged && !isTerminal && Boolean(buildPromptForStep(machine));

    // 1. If feedback bumped, speak the localized ack/retry message FIRST.
    if (machine.feedback && machine.feedback.id !== lastFeedbackIdRef.current) {
      lastFeedbackIdRef.current = machine.feedback.id;
      const fbText = buildFeedbackText(machine.feedback);
      if (fbText) onSpeak(fbText, willSpeakPrompt ? undefined : restartListeningIfHandsFree);
    }

    // 2. Then speak the prompt for the current step + candidate. We key
    //    on `step:candidateIndex` so cycling through doctors / slots
    //    re-reads the new candidate's name.
    if (stepChanged) {
      lastStepKeyRef.current = stepKey;
      // For terminal feedback states (booking, done, failed) the prompt
      // IS the feedback — don't double-speak.
      if (!isTerminal) {
        const prompt = buildPromptForStep(machine);
        if (prompt) {
          // Tiny delay so the ack ("Got it — Cardiology") finishes
          // before the next prompt ("Which city?") starts. 250ms is
          // shorter than the inter-word silence in our TTS prompts so
          // it doesn't feel sluggish.
          window.setTimeout(() => onSpeak(prompt, restartListeningIfHandsFree), 250);
        }
      } else {
        const prompt = buildPromptForStep(machine);
        if (prompt) onSpeak(prompt);
      }
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [machine.step, machine.gatheringNeed, machine.candidateIndex, machine.feedback?.id]);

  /** Map a structured feedback event to a spoken string. */
  function buildFeedbackText(fb: NonNullable<typeof machine.feedback>): string {
    // Phase 5 — `gathering-reply` carries the LLM's (or offline-fallback's)
    // own localized acknowledgement verbatim in `vars.text`, not a static
    // template key — this is what makes the "step 1, step 2" feel go away:
    // Aria's ack actually reflects what the patient said, every turn.
    if (fb.messageKey === "gathering-reply") {
      return fb.vars?.text ?? "";
    }
    const key = fb.messageKey;
    const vars = fb.vars ?? {};
    // Ack messages live under v.ack.*; retry messages under v.retry.*.
    // The key dictionary covers every VoiceFeedbackKey emitted by the hook.
    const ackMap: Record<string, string | undefined> = {
      "ack-consent":     v.ack.consent,
      "ack-mode":        v.ack.mode,
      "ack-doctor":      v.ack.doctor,
      "ack-date":        v.ack.date,
      "ack-slot":        v.ack.slot,
      "ack-session":     v.ack.session,
      "ack-name":        v.ack.name,
      "ack-phone":       v.ack.phone,
      "ack-phone-redo":  v.ack.phoneRedo,
      "ack-complaint":   v.ack.complaint,
      "next-doctor":     v.ack.nextDoctor,
      "prev-doctor":     v.ack.prevDoctor,
      "next-slot":       v.ack.nextSlot,
      "prev-slot":       v.ack.prevSlot,
      "next-session":    v.ack.nextSession,
      "prev-session":    v.ack.prevSession,
      "next-patient":    v.ack.nextPatient,
      "prev-patient":    v.ack.prevPatient,
      "ack-otp":         v.ack.otp,
      "ack-patient":     v.ack.patient,
      "ack-greeting-yes": v.ack.greetingYes,
      "ack-greeting-no":  v.ack.greetingNo,
      "restarted":       v.ack.restarted,
      "declined":        v.ack.declined,
    };
    const retryMap: Record<string, string | undefined> = {
      "retry-consent":   v.retry.consent,
      "retry-doctor":    v.retry.doctor,
      "retry-date":      v.retry.date,
      "retry-slot":      v.retry.slot,
      "retry-session":   v.retry.session,
      "retry-name":      v.retry.name,
      "retry-phone":     v.retry.phone,
      "retry-yesno":     v.retry.yesNo,
      "retry-complaint": v.retry.complaint,
      "retry-otp":       v.retry.otp,
      "retry-patient":   v.retry.patient,
      "retry-greeting":  v.retry.greeting,
      "retry-gathering": v.retry.gathering,
      "no-doctors":      v.retry.noDoctors,
      "no-slots":        v.retry.noSlots,
      "no-sessions":     v.retry.noSessions,
    };
    const tpl = ackMap[key] ?? retryMap[key];
    if (!tpl) return "";
    return fill(tpl, vars);
  }

  /** Compose the human prompt for the current step (used both for TTS
   *  and as the visible "Now: …" label inside the panel). */
  function buildPromptForStep(m: ReturnType<typeof useVoiceBooking>): string {
    const p = v.prompts;
    const s = m.slots;
    switch (m.step) {
      case "consent":       return p.consent;
      // Phase 5 — `gathering` replaces the old mode/specialty/city/
      // doctor_pick/date/slot_pick/session_pick chain with one flexible
      // step; `gatheringNeed` says which sub-question is still open. The
      // LLM's own natural reply (`gathering-reply` feedback, spoken just
      // before this) already acknowledges what was understood — this is
      // only the fallback "ask for the next thing" prompt, reused
      // verbatim from the pre-Phase-5 step prompts.
      case "gathering": {
        switch (m.gatheringNeed) {
          case "mode":      return p.mode;
          case "specialty": return p.specialty;
          case "city":      return p.city;
          case "doctor_confirm": {
            const list = m.doctorCandidates;
            const doc = list[m.candidateIndex];
            if (!doc) return "";
            return fill(p.doctor_pick, { n: m.candidateIndex + 1, total: list.length, name: doc.full_name });
          }
          case "time":      return p.gatheringTime;
          case "no_match":  return p.gatheringNoMatch;
          default:          return "";
        }
      }
      case "greeting_repeat": {
        const name = m.greetingHistory?.last_doctor_name;
        return name ? fill(p.greetingRepeat, { name }) : "";
      }
      case "phone":         return p.phone;
      case "phone_confirm": return fill(p.phone_confirm, { phone: s.phone ?? "" });
      case "otp_verify":    return p.otp_verify;
      case "patient_confirm": {
        const candidate = m.patientCandidates[0];
        return candidate ? fill(p.patient_confirm, { name: candidate.name }) : "";
      }
      case "patient_pick": {
        const list = m.patientCandidates;
        const patient = list[m.candidateIndex];
        if (!patient) return "";
        return fill(p.patient_pick, { n: m.candidateIndex + 1, total: list.length, name: patient.name });
      }
      case "name":          return p.name;
      case "complaint":     return p.complaint;
      case "confirm":
        // OPD reads back the session (no clock time was actually picked
        // by the patient — that's the point of a token queue) and warns
        // a token will be issued; Teleconsult keeps the existing readback.
        return s.mode === "opd"
          ? fill(p.confirmOpd, {
              doctor: s.doctor?.full_name ?? "",
              city:   s.city ?? "",
              date:   s.session?.session_date ?? "",
              time:   s.session?.start_time ?? "",
              name:   s.name ?? "",
              phone:  s.phone ?? "",
              complaint: s.complaint ?? "",
            })
          : fill(p.confirm, {
              doctor: s.doctor?.full_name ?? "",
              city:   s.city ?? "",
              date:   s.date ?? "",
              time:   s.slot?.start_time ?? "",
              name:   s.name ?? "",
              phone:  s.phone ?? "",
              complaint: s.complaint ?? "",
            });
      case "booking":       return p.booking;
      case "done":
        // Backend response carries a localized success message (incl.
        // token number + ETA for OPD) — prefer it over the static prompt.
        return m.bookingResult?.message?.trim() || p.done;
      case "failed":
        // M19.2 — surface the real backend rejection (e.g. "slot already
        // booked", "consent missing") instead of the generic "Booking
        // failed" placeholder. Without this the patient has no way to
        // tell what went wrong.
        return m.bookingResult?.message?.trim() || p.failed;
      default:              return "";
    }
  }

  /** Hand booking-success result up to the parent for a chat bubble.
   *  Use the backend's full message (includes the booking reference +
   *  call-centre number) — falls back to the static localized success
   *  prompt + reference if the backend response is empty. */
  useEffect(() => {
    if (machine.step === "done" && machine.bookingResult?.success) {
      const backendMsg = machine.bookingResult.message?.trim();
      const ref = machine.bookingResult.booking_reference ?? "";
      onBooked(backendMsg || `${v.prompts.done} ${ref}`);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [machine.step, machine.bookingResult]);

  // ── Mic toggle ─────────────────────────────────────────────────────
  const handleMic = useCallback(() => {
    if (voice.isListening) {
      voice.stopListening();
    } else if (voice.isSupported) {
      voice.startListening();
    }
  }, [voice]);

  // ── Render ─────────────────────────────────────────────────────────
  const currentPrompt = buildPromptForStep(machine);
  const isOpd = machine.slots.mode === "opd";
  const slotEntries: { label: string; value: string | null; key: keyof typeof v.slotLabels }[] = [
    { key: "mode",      label: v.slotLabels.mode,      value: machine.slots.mode === "opd" ? b.mode.opd : machine.slots.mode === "teleconsult" ? b.mode.teleconsult : null },
    { key: "specialty", label: v.slotLabels.specialty, value: machine.slots.specialty },
    { key: "city",      label: v.slotLabels.city,      value: machine.slots.city },
    { key: "doctor",    label: v.slotLabels.doctor,    value: machine.slots.doctor?.full_name ?? null },
    ...(isOpd
      ? [{ key: "session" as const, label: v.slotLabels.session, value: machine.slots.session ? `${machine.slots.session.session_date} ${machine.slots.session.start_time}` : null }]
      : [
          { key: "date" as const, label: v.slotLabels.date, value: machine.slots.date },
          { key: "slot" as const, label: v.slotLabels.slot, value: machine.slots.slot?.start_time ?? null },
        ]),
    { key: "phone",     label: v.slotLabels.phone,     value: machine.slots.phone },
    { key: "name",      label: v.slotLabels.name,      value: machine.slots.name },
    { key: "complaint", label: v.slotLabels.complaint, value: machine.slots.complaint },
  ];

  return (
    <div className="rounded-2xl overflow-hidden border border-cyan-200/60 shadow-md shadow-cyan-200/30 bg-gradient-to-br from-cyan-50/70 via-white to-violet-50/70">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-cyan-200/40 bg-white/60">
        <div className="flex items-center gap-1.5">
          <Sparkles className="h-3.5 w-3.5 text-violet-600" aria-hidden />
          <span className="text-[11px] font-semibold text-foreground">{v.panelTitle}</span>
        </div>
        <button
          onClick={onCancel}
          className="text-muted-foreground hover:text-rose-600 transition-colors"
          aria-label={v.cancel}
        >
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      </div>

      {/* Body */}
      <div className="p-3 space-y-2.5">
        {/* Fallback banner — only after MAX_FAILURES exceeded */}
        {machine.needsFallback && (
          <div className="rounded-lg bg-amber-50 border border-amber-200 px-2.5 py-1.5 text-[10px] text-amber-800 flex items-center justify-between gap-2">
            <span>{v.fallbackBanner}</span>
            <Button
              size="sm"
              variant="outline"
              onClick={onSwitchToForm}
              className="h-6 text-[10px] border-amber-400 text-amber-700 hover:bg-amber-100"
            >
              <FormInput className="h-3 w-3 mr-1" aria-hidden />
              {v.switchToForm}
            </Button>
          </div>
        )}

        {/* Current prompt */}
        <div>
          <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold mb-1">
            {v.currentStep}
          </p>
          <p className="text-[12px] leading-snug text-foreground min-h-[2.4rem]">
            {machine.step === "booking" || machine.isBooking ? (
              <span className="flex items-center gap-1.5"><Loader2 className="h-3 w-3 animate-spin" aria-hidden /> {currentPrompt}</span>
            ) : machine.step === "done" ? (
              <span className="flex items-center gap-1.5 text-emerald-700"><CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> {currentPrompt}</span>
            ) : machine.step === "failed" ? (
              <span className="flex items-center gap-1.5 text-rose-700"><XCircle className="h-3.5 w-3.5" aria-hidden /> {currentPrompt}</span>
            ) : (
              currentPrompt
            )}
          </p>
        </div>

        {/* Phase 1 fix — DPDP consent step. The panel used to start
            straight at `specialty` and the hook fired every booking with
            `consent_given: true` hardcoded; this is the real gate, tap
            or spoken. */}
        {machine.step === "consent" && (
          <div className="space-y-1.5">
            <div className="flex items-start gap-1.5 rounded-lg border border-cyan-200/50 bg-cyan-50/60 dark:bg-cyan-950/20 px-2 py-1.5">
              <Shield className="h-3 w-3 text-cyan-600 shrink-0 mt-0.5" aria-hidden />
              <p className="text-[9px] leading-snug text-muted-foreground">{t.aria.consent.body}</p>
            </div>
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() => machine.pickConsent(true)}
                className="flex-1 h-9 gap-1 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-white text-[11px]"
              >
                <Check className="h-3.5 w-3.5" aria-hidden />
                {t.aria.consent.accept}
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => machine.pickConsent(false)}
                className="flex-1 h-9 text-[11px]"
              >
                <X className="h-3.5 w-3.5 mr-1" aria-hidden />
                {t.aria.consent.decline}
              </Button>
            </div>
          </div>
        )}

        {/* Phase 5 — personalization. Only shown when identity resolved to
            a patient with prior booking history; "yes" prefills mode +
            specialty + city + doctor and jumps straight to the time
            question, "no" starts `gathering` fresh. */}
        {machine.step === "greeting_repeat" && machine.greetingHistory?.last_doctor_name && (
          <div className="space-y-1.5">
            <div className="flex items-start gap-1.5 rounded-lg border border-violet-200/50 bg-violet-50/60 dark:bg-violet-950/20 px-2 py-1.5">
              <History className="h-3 w-3 text-violet-600 shrink-0 mt-0.5" aria-hidden />
              <p className="text-[9px] leading-snug text-muted-foreground">
                {fill(v.greetingHint, { name: machine.greetingHistory.last_doctor_name })}
              </p>
            </div>
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() => void machine.submitVoice("yes")}
                disabled={machine.isProcessing}
                className="flex-1 h-9 gap-1 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-white text-[11px]"
              >
                <Check className="h-3.5 w-3.5" aria-hidden />
                {fill(v.greetingYesLabel, { name: machine.greetingHistory.last_doctor_name })}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={machine.isProcessing}
                onClick={() => void machine.submitVoice("no")}
                className="flex-1 h-9 text-[11px]"
              >
                {v.greetingNoLabel}
              </Button>
            </div>
          </div>
        )}

        {/* Mode step — In-person (OPD, token queue) vs Video (Teleconsult
            slot). Genuinely different booking mechanisms, not cosmetic —
            see `AriaBookingRequest` in lib/api.ts. Now a `gathering`
            sub-question rather than its own step. */}
        {machine.step === "gathering" && machine.gatheringNeed === "mode" && (
          <div className="space-y-1.5">
            <button
              type="button"
              onClick={() => void machine.pickMode("opd")}
              className="w-full text-left rounded-lg border border-cyan-200/50 bg-white/70 hover:border-cyan-400 hover:bg-cyan-50/60 transition-colors p-2 flex items-center gap-2"
            >
              <div className="h-7 w-7 rounded-full bg-cyan-500/15 flex items-center justify-center shrink-0">
                <Hospital className="h-3.5 w-3.5 text-cyan-700" aria-hidden />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-semibold">{b.mode.opd}</p>
                <p className="text-[9px] text-muted-foreground">{b.mode.opdHint}</p>
              </div>
            </button>
            <button
              type="button"
              onClick={() => void machine.pickMode("teleconsult")}
              className="w-full text-left rounded-lg border border-cyan-200/50 bg-white/70 hover:border-cyan-400 hover:bg-cyan-50/60 transition-colors p-2 flex items-center gap-2"
            >
              <div className="h-7 w-7 rounded-full bg-violet-500/15 flex items-center justify-center shrink-0">
                <Video className="h-3.5 w-3.5 text-violet-700" aria-hidden />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-semibold">{b.mode.teleconsult}</p>
                <p className="text-[9px] text-muted-foreground">{b.mode.teleconsultHint}</p>
              </div>
            </button>
          </div>
        )}

        {/* ── Tap-OR-speak pickers ──────────────────────────────────────
            All of these are `gathering` sub-questions now (Phase 5), not
            standalone steps — gated on `gatheringNeed` instead of `step`.
            The patient can still say a full sentence into the mic below
            ("cardiologist in Kanpur tomorrow morning") and the LLM turn
            resolves everything at once; these cards are the fast tap
            path for the same data, never routed through the LLM. */}

        {/* Doctor card grid */}
        {machine.step === "gathering" && machine.gatheringNeed === "doctor_confirm" && machine.doctorCandidates.length > 0 && (
          <div className="space-y-1.5">
            <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold flex items-center gap-1">
              <Stethoscope className="h-2.5 w-2.5" aria-hidden />
              {v.pickADoctor} <span className="text-cyan-600 normal-case font-normal lowercase">— {v.orTapBelow}</span>
            </p>
            <div className="grid grid-cols-1 gap-1.5">
              {machine.doctorCandidates.map((doc, i) => (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => machine.pickDoctor(i)}
                  disabled={machine.isProcessing}
                  className={cn(
                    "w-full text-left rounded-lg border p-2 transition-all",
                    "bg-white/70 hover:bg-cyan-50/80 hover:border-cyan-400",
                    "disabled:opacity-50 disabled:cursor-not-allowed",
                    i === machine.candidateIndex
                      ? "border-cyan-400 ring-1 ring-cyan-300/50 shadow-sm"
                      : "border-cyan-200/50",
                  )}
                >
                  <div className="flex items-start gap-2">
                    <div className="h-7 w-7 rounded-full bg-gradient-to-br from-cyan-500 to-violet-600 text-white flex items-center justify-center text-[10px] font-bold shrink-0">
                      {(doc.full_name.match(/Dr\.?\s+(\w)/i)?.[1] ?? doc.full_name[0]).toUpperCase()}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-[11px] font-semibold leading-tight truncate">{doc.full_name}</p>
                      <p className="text-[9px] text-muted-foreground leading-tight mt-0.5 flex items-center gap-1 truncate">
                        <Stethoscope className="h-2 w-2 shrink-0" aria-hidden />
                        <span className="truncate">{doc.specialty}</span>
                      </p>
                      <p className="text-[9px] text-muted-foreground leading-tight mt-0.5 flex items-center gap-1 truncate">
                        <Building2 className="h-2 w-2 shrink-0" aria-hidden />
                        <span className="truncate">{doc.hospital}, {doc.city}</span>
                      </p>
                      <div className="flex items-center gap-2 mt-0.5 text-[9px] text-muted-foreground">
                        {doc.rating > 0 && (
                          <span className="flex items-center gap-0.5 text-amber-600">
                            <Star className="h-2 w-2 fill-current" aria-hidden />
                            {doc.rating.toFixed(1)}
                          </span>
                        )}
                        <span>₹{doc.consultation_fee}</span>
                      </div>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Available-dates chip grid — Teleconsult only, shown until a
            date is picked (then the slot grid below takes over). */}
        {machine.step === "gathering" && machine.gatheringNeed === "time"
          && machine.slots.mode === "teleconsult" && !machine.slots.date && (
          <div className="space-y-1.5">
            <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold flex items-center gap-1">
              <Calendar className="h-2.5 w-2.5" aria-hidden />
              {v.availableDays} <span className="text-cyan-600 normal-case font-normal lowercase">— {v.orTapBelow}</span>
            </p>
            {machine.isLoadingDates ? (
              <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground italic">
                <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                {v.loadingDates}
              </div>
            ) : machine.availableDates.length === 0 ? (
              <p className="text-[10px] text-muted-foreground italic">{v.noAvailableDates}</p>
            ) : (
              <div className="grid grid-cols-3 sm:grid-cols-2 gap-1.5">
                {machine.availableDates.map((d) => {
                  const isPicked = machine.slots.date === d.date;
                  // Render as "Sat 30" — short weekday + day-of-month
                  const dayNum = d.date.slice(-2);
                  return (
                    <button
                      key={d.date}
                      type="button"
                      onClick={() => machine.pickDate(d.date)}
                      disabled={machine.isProcessing}
                      className={cn(
                        "rounded-lg border px-2 py-1.5 text-center transition-all",
                        "bg-white/70 hover:bg-cyan-50/80 hover:border-cyan-400",
                        "disabled:opacity-50 disabled:cursor-not-allowed",
                        isPicked
                          ? "border-cyan-400 ring-1 ring-cyan-300/50 shadow-sm"
                          : "border-cyan-200/50",
                      )}
                      title={d.date}
                    >
                      <p className="text-[10px] font-semibold text-foreground leading-none">{d.weekday}</p>
                      <p className="text-[14px] font-bold text-cyan-600 leading-none mt-0.5">{dayNum}</p>
                      <p className="text-[8px] text-muted-foreground leading-none mt-0.5">
                        {fill(v.slotsLabel, { count: d.slot_count })}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* Time-slot chip grid — Teleconsult, once a date is picked. */}
        {machine.step === "gathering" && machine.gatheringNeed === "time"
          && machine.slots.mode === "teleconsult" && machine.slots.date
          && machine.slotCandidates.length > 0 && (
          <div className="space-y-1.5">
            <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold flex items-center gap-1">
              <Clock className="h-2.5 w-2.5" aria-hidden />
              {v.availableSlots} <span className="text-cyan-600 normal-case font-normal lowercase">— {v.orTapBelow}</span>
            </p>
            <div className="grid grid-cols-3 sm:grid-cols-2 gap-1.5">
              {machine.slotCandidates.map((s, i) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => machine.pickSlot(i)}
                  disabled={machine.isProcessing}
                  className={cn(
                    "rounded-lg border px-2 py-1.5 text-center transition-all",
                    "bg-white/70 hover:bg-cyan-50/80 hover:border-cyan-400",
                    "disabled:opacity-50 disabled:cursor-not-allowed",
                    i === machine.candidateIndex
                      ? "border-cyan-400 ring-1 ring-cyan-300/50 shadow-sm"
                      : "border-cyan-200/50",
                  )}
                >
                  <p className="text-[12px] font-bold text-foreground leading-none">{s.start_time}</p>
                  <p className="text-[8px] text-muted-foreground leading-none mt-0.5">
                    – {s.end_time}
                  </p>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* OPD session chip grid — a token queue, not a clock-time slot.
            Full sessions are disabled rather than hidden so the patient
            can see the doctor's schedule even when a given session is
            already full. */}
        {machine.step === "gathering" && machine.gatheringNeed === "time" && machine.slots.mode === "opd" && (
          <div className="space-y-1.5">
            <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold flex items-center gap-1">
              <Ticket className="h-2.5 w-2.5" aria-hidden />
              {v.availableSessions} <span className="text-cyan-600 normal-case font-normal lowercase">— {v.orTapBelow}</span>
            </p>
            {machine.isLoadingSessions ? (
              <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground italic">
                <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                {v.loadingSessions}
              </div>
            ) : machine.sessionCandidates.length === 0 ? (
              <p className="text-[10px] text-muted-foreground italic">{v.noAvailableSessions}</p>
            ) : (
              <div className="grid grid-cols-1 gap-1.5">
                {machine.sessionCandidates.map((session, i) => (
                  <button
                    key={session.id}
                    type="button"
                    onClick={() => machine.pickSession(i)}
                    disabled={machine.isProcessing || session.is_full}
                    className={cn(
                      "w-full text-left rounded-lg border px-2 py-1.5 transition-all flex items-center justify-between gap-1.5",
                      "bg-white/70 hover:bg-cyan-50/80 hover:border-cyan-400",
                      "disabled:opacity-50 disabled:cursor-not-allowed",
                      i === machine.candidateIndex
                        ? "border-cyan-400 ring-1 ring-cyan-300/50 shadow-sm"
                        : "border-cyan-200/50",
                    )}
                  >
                    <span className="text-[11px] font-semibold">
                      {session.weekday} {session.session_date} · {session.start_time}–{session.end_time}
                    </span>
                    <span className="text-[9px] text-muted-foreground shrink-0">
                      {session.is_full ? b.mode.sessionFull : fill(v.tokensLeftLabel, { count: session.tokens_remaining })}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Phase 5 — "nothing free in that window" alternatives chip grid.
            The exact behavior asked for after live testing: don't just say
            "no slots" and stop — offer the 2-3 closest real alternatives,
            tappable (or speakable) instead of a dead end. */}
        {machine.step === "gathering" && machine.gatheringNeed === "no_match" && machine.alternativeOptions.length > 0 && (
          <div className="space-y-1.5">
            <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold flex items-center gap-1">
              <Clock className="h-2.5 w-2.5" aria-hidden />
              {v.closestAlternatives}
            </p>
            <div className="grid grid-cols-1 gap-1.5">
              {machine.alternativeOptions.map((opt, i) => {
                const isSession = machine.slots.mode === "opd";
                const label = isSession
                  ? `${(opt as AriaOpdSession).weekday} ${(opt as AriaOpdSession).session_date} · ${(opt as AriaOpdSession).start_time}–${(opt as AriaOpdSession).end_time}`
                  : `${(opt as AriaBookingSlot).date} · ${(opt as AriaBookingSlot).start_time}–${(opt as AriaBookingSlot).end_time}`;
                return (
                  <button
                    key={isSession ? (opt as AriaOpdSession).id : (opt as AriaBookingSlot).id}
                    type="button"
                    onClick={() => machine.pickAlternative(i)}
                    disabled={machine.isProcessing}
                    className={cn(
                      "w-full text-left rounded-lg border px-2 py-1.5 transition-all",
                      "bg-white/70 hover:bg-cyan-50/80 hover:border-cyan-400 border-cyan-200/50",
                      "disabled:opacity-50 disabled:cursor-not-allowed",
                    )}
                  >
                    <span className="text-[11px] font-semibold">{label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Phase 3 — patient confirm (single roster match) tap buttons.
            "Yes" books for that family member; "No" falls through to the
            `name` step to add someone new under this verified phone. */}
        {machine.step === "patient_confirm" && machine.patientCandidates[0] && (
          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={() => void machine.submitVoice("yes")}
              disabled={machine.isProcessing}
              className="flex-1 h-8 gap-1 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-white text-[11px]"
            >
              <Check className="h-3 w-3" aria-hidden />
              {machine.patientCandidates[0].name}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={machine.isProcessing}
              onClick={() => void machine.submitVoice("no")}
              className="flex-1 h-8 text-[11px]"
            >
              {v.notThem}
            </Button>
          </div>
        )}

        {/* Phase 3 — patient roster card grid (multiple family members
            under this verified phone). */}
        {machine.step === "patient_pick" && machine.patientCandidates.length > 0 && (
          <div className="space-y-1.5">
            <p className="text-[9px] uppercase tracking-wider text-muted-foreground font-semibold flex items-center gap-1">
              {v.whoIsThisFor} <span className="text-cyan-600 normal-case font-normal lowercase">— {v.orTapBelow}</span>
            </p>
            <div className="grid grid-cols-1 gap-1.5">
              {machine.patientCandidates.map((patient, i) => (
                <button
                  key={patient.id}
                  type="button"
                  onClick={() => machine.pickPatient(i)}
                  disabled={machine.isProcessing}
                  className={cn(
                    "w-full text-left rounded-lg border p-2 transition-all flex items-center justify-between gap-1.5",
                    "bg-white/70 hover:bg-cyan-50/80 hover:border-cyan-400",
                    "disabled:opacity-50 disabled:cursor-not-allowed",
                    i === machine.candidateIndex
                      ? "border-cyan-400 ring-1 ring-cyan-300/50 shadow-sm"
                      : "border-cyan-200/50",
                  )}
                >
                  <span className="text-[11px] font-semibold">{patient.name}</span>
                  {patient.age != null && (
                    <span className="text-[9px] text-muted-foreground shrink-0">{patient.age}y</span>
                  )}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Mic + transcript — hidden in terminal states */}
        {!(machine.step === "booking" || machine.step === "done" || machine.step === "failed") && (
          <div className="flex flex-col items-center gap-1.5">
            <button
              type="button"
              onClick={handleMic}
              disabled={!voice.isSupported || machine.isProcessing}
              className={cn(
                // M19.2 — bump touch target to 56px on mobile (Apple HIG
                // minimum is 44pt, Material is 48dp; 56 keeps it comfy
                // even with thumbs). Stays 48px on desktop where the
                // panel is narrower.
                "h-14 w-14 sm:h-12 sm:w-12 rounded-full flex items-center justify-center transition-all shadow-md",
                voice.isListening
                  ? "bg-rose-500 hover:bg-rose-600 text-white shadow-rose-500/40 motion-safe:animate-pulse"
                  : "bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-white",
                "disabled:opacity-50 disabled:cursor-not-allowed",
              )}
              aria-label={voice.isListening ? v.tapToStop : v.tapToSpeak}
            >
              {voice.isListening
                ? <MicOff className="h-6 w-6 sm:h-5 sm:w-5" aria-hidden />
                : <Mic className="h-6 w-6 sm:h-5 sm:w-5" aria-hidden />}
            </button>
            <p className="text-[11px] sm:text-[10px] text-muted-foreground text-center">
              {machine.isProcessing
                ? v.processing
                : voice.isListening
                ? v.listening
                : v.tapToSpeak}
            </p>
            {voice.transcript && (
              <p className="text-[11px] italic text-foreground/80 text-center w-full max-w-full break-words line-clamp-2">
                "{voice.transcript}"
              </p>
            )}
          </div>
        )}

        {/* M19.2 — retry-on-fail card. Patients hit this when the slot
            was snapped up by another booking between their "yes" and
            our POST. Without this, the only escape was the X button. */}
        {machine.step === "failed" && (
          <div className="flex flex-col items-center gap-2 py-1">
            <Button
              size="sm"
              onClick={machine.retryBooking}
              className="h-9 px-4 text-[11px] gap-1.5 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-white shadow-md shadow-cyan-500/30"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
              {v.retryAgain}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={onSwitchToForm}
              className="h-8 text-[10px] border-amber-400 text-amber-700 hover:bg-amber-100"
            >
              <FormInput className="h-3 w-3 mr-1" aria-hidden />
              {v.switchToForm}
            </Button>
          </div>
        )}

        {/* Filled slots summary.
            - 2-column grid for in-progress steps (tight + space-efficient
              for the narrow desktop chat panel).
            - 1-column on terminal states (done/failed) where the patient
              needs to read full values — no more truncation, no more
              "Doctor: Dr. Abh…" mystery.
            Each cell uses `min-w-0` + `break-words` so long values wrap
            to a second line instead of overflowing horizontally (the
            M19.2 fix the user flagged on mobile). */}
        <div
          className={cn(
            "border-t border-cyan-200/30 pt-2 grid gap-x-3 gap-y-1 text-[11px] sm:text-[10px]",
            machine.step === "done" || machine.step === "failed"
              ? "grid-cols-1"
              : "grid-cols-2",
          )}
        >
          {slotEntries.map((e) => (
            <div
              key={e.key}
              className="flex items-start gap-1 min-w-0"
              title={e.value ?? undefined}
            >
              {e.value
                ? <CheckCircle2 className="h-3 w-3 sm:h-2.5 sm:w-2.5 text-emerald-600 shrink-0 mt-0.5" aria-hidden />
                : <ChevronRight className="h-3 w-3 sm:h-2.5 sm:w-2.5 text-muted-foreground/40 shrink-0 mt-0.5" aria-hidden />}
              <span className="text-muted-foreground shrink-0">{e.label}:</span>
              <span className="font-medium text-foreground min-w-0 break-words">{e.value ?? "—"}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
