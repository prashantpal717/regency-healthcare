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
  Star, Building2,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAriaVoice } from "./useAriaVoice";
import { useVoiceBooking } from "./useVoiceBooking";
import { cn } from "@/lib/utils";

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
   *  parent owns the TTS engine since other Aria messages also use it. */
  onSpeak: (text: string) => void;
}

/** Substitutes ``{key}`` placeholders inside a prompt template. */
function fill(tpl: string, vars: Record<string, string | number>): string {
  return tpl.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

export function VoiceBookingPanel({
  language, onCancel, onSwitchToForm, onBooked, onSpeak,
}: VoiceBookingPanelProps) {
  const { t } = useI18n();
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
    // 1. If feedback bumped, speak the localized ack/retry message FIRST.
    if (machine.feedback && machine.feedback.id !== lastFeedbackIdRef.current) {
      lastFeedbackIdRef.current = machine.feedback.id;
      const fbText = buildFeedbackText(machine.feedback);
      if (fbText) onSpeak(fbText);
    }

    // 2. Then speak the prompt for the current step + candidate. We key
    //    on `step:candidateIndex` so cycling through doctors / slots
    //    re-reads the new candidate's name.
    const stepKey = `${machine.step}:${machine.candidateIndex}`;
    if (stepKey !== lastStepKeyRef.current) {
      lastStepKeyRef.current = stepKey;
      // For terminal feedback states (booking, done, failed) the prompt
      // IS the feedback — don't double-speak.
      if (machine.step !== "booking" && machine.step !== "done" && machine.step !== "failed") {
        const prompt = buildPromptForStep(machine);
        if (prompt) {
          // Tiny delay so the ack ("Got it — Cardiology") finishes
          // before the next prompt ("Which city?") starts. 250ms is
          // shorter than the inter-word silence in our TTS prompts so
          // it doesn't feel sluggish.
          window.setTimeout(() => onSpeak(prompt), 250);
        }
      } else {
        const prompt = buildPromptForStep(machine);
        if (prompt) onSpeak(prompt);
      }
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [machine.step, machine.candidateIndex, machine.feedback?.id]);

  /** Map a structured feedback event to a spoken string. */
  function buildFeedbackText(fb: NonNullable<typeof machine.feedback>): string {
    const key = fb.messageKey;
    const vars = fb.vars ?? {};
    // Ack messages live under v.ack.*; retry messages under v.retry.*.
    // The key dictionary covers every VoiceFeedbackKey emitted by the hook.
    const ackMap: Record<string, string | undefined> = {
      "ack-specialty":   v.ack.specialty,
      "ack-city":        v.ack.city,
      "ack-doctor":      v.ack.doctor,
      "ack-date":        v.ack.date,
      "ack-slot":        v.ack.slot,
      "ack-name":        v.ack.name,
      "ack-phone":       v.ack.phone,
      "ack-phone-redo":  v.ack.phoneRedo,
      "ack-complaint":   v.ack.complaint,
      "next-doctor":     v.ack.nextDoctor,
      "prev-doctor":     v.ack.prevDoctor,
      "next-slot":       v.ack.nextSlot,
      "prev-slot":       v.ack.prevSlot,
      "restarted":       v.ack.restarted,
    };
    const retryMap: Record<string, string | undefined> = {
      "retry-specialty": v.retry.specialty,
      "retry-city":      v.retry.city,
      "retry-doctor":    v.retry.doctor,
      "retry-date":      v.retry.date,
      "retry-slot":      v.retry.slot,
      "retry-name":      v.retry.name,
      "retry-phone":     v.retry.phone,
      "retry-yesno":     v.retry.yesNo,
      "retry-complaint": v.retry.complaint,
      "no-doctors":      v.retry.noDoctors,
      "no-slots":        v.retry.noSlots,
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
      case "specialty":     return p.specialty;
      case "city":          return p.city;
      case "doctor_pick": {
        const list = m.doctorCandidates;
        const doc = list[m.candidateIndex];
        if (!doc) return "";
        return fill(p.doctor_pick, { n: m.candidateIndex + 1, total: list.length, name: doc.full_name });
      }
      case "date":          return p.date;
      case "slot_pick": {
        const list = m.slotCandidates;
        const slot = list[m.candidateIndex];
        if (!slot) return "";
        return fill(p.slot_pick, { n: m.candidateIndex + 1, total: list.length, time: slot.start_time });
      }
      case "name":          return p.name;
      case "phone":         return p.phone;
      case "phone_confirm": return fill(p.phone_confirm, { phone: s.phone ?? "" });
      case "complaint":     return p.complaint;
      case "confirm":       return fill(p.confirm, {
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
        // Backend response carries a localized success message — prefer
        // it over the static prompt so the patient hears the booking
        // reference read back. Fall back to the prompt if no message.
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
  const slotEntries: { label: string; value: string | null; key: keyof typeof v.slotLabels }[] = [
    { key: "specialty", label: v.slotLabels.specialty, value: machine.slots.specialty },
    { key: "city",      label: v.slotLabels.city,      value: machine.slots.city },
    { key: "doctor",    label: v.slotLabels.doctor,    value: machine.slots.doctor?.full_name ?? null },
    { key: "date",      label: v.slotLabels.date,      value: machine.slots.date },
    { key: "slot",      label: v.slotLabels.slot,      value: machine.slots.slot?.start_time ?? null },
    { key: "name",      label: v.slotLabels.name,      value: machine.slots.name },
    { key: "phone",     label: v.slotLabels.phone,     value: machine.slots.phone },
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

        {/* ── M19.6 — Tap-OR-speak pickers ──────────────────────────────
            On doctor_pick / date / slot_pick steps, render the available
            options as tappable cards. The patient can still use voice
            via the mic below ("yes" / "next" / "first" / speak the date)
            — the two paths share state, so a tap and a voice command
            are interchangeable at every step. */}

        {/* Doctor card grid */}
        {machine.step === "doctor_pick" && machine.doctorCandidates.length > 0 && (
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

        {/* Available-dates chip grid */}
        {machine.step === "date" && (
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

        {/* Time-slot chip grid */}
        {machine.step === "slot_pick" && machine.slotCandidates.length > 0 && (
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
