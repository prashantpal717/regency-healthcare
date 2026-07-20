"use client";

/**
 * AriaChat — chat-panel body (everything inside the drawer).
 *
 * Three vertical bands inside a flex column:
 *   1. Sub-header   — status pill + language picker + clear-chat link.
 *   2. Transcript   — auto-scrolling list of bubbles + overlays (consent /
 *                     booking flow). Background is transparent so the
 *                     widget's mesh-gradient shows through.
 *   3. Input bar    — quick-book chip, mic, text input, send button.
 *
 * Sizing
 * ------
 * The whole layout targets the new 360×540 panel. Text is 12-13px,
 * paddings are tight (py-1.5 / py-2) so 5-6 bubbles fit on screen at once
 * without scrolling.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { Send, CalendarClock, Loader2, Volume2, VolumeX, Mic as MicIcon, ClipboardList } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

import { useAriaChat } from "./useAriaChat";
import { useAriaVoice } from "./useAriaVoice";
import { AriaBubble } from "./AriaBubble";
import { AriaVoiceButton } from "./AriaVoiceButton";
import { ConsentDialog } from "./ConsentDialog";
import { LanguageSelector } from "./LanguageSelector";
import { BookingFlow } from "./BookingFlow";
import { VoiceBookingPanel } from "./VoiceBookingPanel";
import { ManageBookingFlow } from "./ManageBookingFlow";
import { AriaIcon } from "./AriaIcon";

interface AriaChatProps {
  /** Greeting string for the current locale — pushed once on first mount. */
  greeting: string;
}

export function AriaChat({ greeting }: AriaChatProps) {
  const { t } = useI18n();
  const chat = useAriaChat();

  const [input, setInput] = useState("");
  const [pendingConsent, setPendingConsent] = useState(false);
  const [showBooking, setShowBooking] = useState(false);
  // Separate flag — voice booking and form booking are mutually
  // exclusive but tracked independently so the fallback transition
  // ("voice failed → form") doesn't have to thread through one shared
  // state.
  const [showVoiceBooking, setShowVoiceBooking] = useState(false);
  // Phase 2 — manage (cancel/reschedule) is its own mutually-exclusive
  // overlay, same pattern as the booking ones above.
  const [showManageBooking, setShowManageBooking] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Seed greeting on first mount (the hook itself guards against duplicates).
  useEffect(() => {
    chat.pushGreeting(greeting);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [greeting]);

  // Auto-scroll on every new message / overlay change.
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [chat.messages.length, pendingConsent, showBooking]);

  const voice = useAriaVoice({
    language: chat.language,
    onTranscriptComplete: async (text) => {
      // Don't force `voice: true` here — let the global mute preference
      // win. If the user explicitly muted, they don't want sudden audio
      // just because they happened to dictate this turn. The auto-play
      // effect below still triggers when audio comes back.
      await chat.sendMessage(text);
    },
  });

  // Auto-play TTS for any newly-arrived Aria message that carries audio.
  // Honour the user's mute preference — when muted we don't even play the
  // audio the backend sent (though the backend should have skipped TTS
  // entirely once it saw `voice_response: false`).
  useEffect(() => {
    const last = chat.messages[chat.messages.length - 1];
    if (last && last.role === "aria" && last.audioBase64 && !chat.voiceMuted) {
      voice.playAudio(last.audioBase64);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chat.messages.length, chat.voiceMuted]);

  // Single handler for the speaker icon — stops any in-flight playback and
  // flips the persistent mute preference. Clicking while Aria is speaking
  // acts as an immediate "shut up" without losing the toggle's mute role.
  // `stopAudio` is unconditional and covers BOTH engines (backend MP3 and
  // the booking panel's browser TTS via the shared queue) — the M20 fix
  // for "the speaker icon didn't stop the voice-booking prompts".
  const handleVoiceToggle = () => {
    voice.stopAudio();
    chat.toggleVoiceMuted();
  };

  // Surface inline consent dialog when Aria's reply hints DPDP is needed.
  useEffect(() => {
    const last = chat.messages[chat.messages.length - 1];
    if (last?.role === "aria" && last.content.includes("DPDP") && !chat.consentGiven) {
      setPendingConsent(true);
    }
  }, [chat.messages, chat.consentGiven]);

  const handleSend = async () => {
    const text = input.trim();
    if (!text || chat.isLoading) return;
    setInput("");
    await chat.sendMessage(text);
  };

  const ariaState = useMemo<"idle" | "listening" | "speaking" | "thinking">(() => {
    if (voice.isListening) return "listening";
    if (voice.isSpeaking)  return "speaking";
    if (chat.isLoading)    return "thinking";
    return "idle";
  }, [voice.isListening, voice.isSpeaking, chat.isLoading]);

  // Status pill copy — kept short to fit alongside the language selector.
  const statusCopy =
    ariaState === "thinking"  ? t.aria.thinking  :
    ariaState === "listening" ? t.aria.listening :
    ariaState === "speaking"  ? t.aria.speaking  :
                                t.aria.subtitle;

  return (
    <div className="flex flex-col h-full">
      {/* ── Status / language sub-header — single row, very compact ────
          Phase 4 — near-solid, no own blur. `AriaWidget.tsx`'s outer panel
          is the single glass layer for this whole widget; every inner band
          used to carry its own `backdrop-blur-*` too, which is the stacked-
          glass-panes anti-pattern Apple's Liquid Glass launch was
          criticised for. Bumped opacity so it still reads as one calm tile,
          not a see-through strip over sharp unblurred blobs. */}
      <div className="flex items-center justify-between gap-1 px-2 py-1 border-b border-cyan-200/30 dark:border-cyan-800/30 bg-white/90 dark:bg-slate-900/90 shrink-0">
        <div className="flex items-center gap-1 min-w-0">
          <span
            className={cn(
              "inline-block h-1.5 w-1.5 rounded-full shrink-0",
              ariaState === "idle"      ? "bg-emerald-500 motion-safe:animate-pulse" :
              ariaState === "listening" ? "bg-rose-500 motion-safe:animate-pulse" :
              ariaState === "speaking"  ? "bg-cyan-500 motion-safe:animate-pulse" :
                                          "bg-amber-500 motion-safe:animate-pulse",
            )}
          />
          <span className="text-[9px] text-muted-foreground truncate">{statusCopy}</span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <LanguageSelector value={chat.language} onChange={chat.setLanguage} />
          {/* Speaker toggle — single icon does double duty:
              · idle  + unmuted →  Volume2  (click to mute future replies)
              · idle  + muted   →  VolumeX  (click to unmute)
              · speaking         →  Volume2 with cyan pulse (click stops + mutes)
              The button is always rendered so layout stays stable. */}
          <button
            type="button"
            onClick={handleVoiceToggle}
            aria-label={
              voice.isSpeaking
                ? t.aria.stopSpeaking
                : chat.voiceMuted
                ? t.aria.unmuteVoice
                : t.aria.muteVoice
            }
            title={
              voice.isSpeaking
                ? t.aria.stopSpeaking
                : chat.voiceMuted
                ? t.aria.unmuteVoice
                : t.aria.muteVoice
            }
            aria-pressed={chat.voiceMuted}
            className={cn(
              "h-5 w-5 rounded-full flex items-center justify-center transition-colors",
              voice.isSpeaking
                ? "text-cyan-600 motion-safe:animate-pulse"
                : chat.voiceMuted
                ? "text-muted-foreground hover:text-foreground"
                : "text-cyan-600 hover:text-cyan-700",
            )}
          >
            {chat.voiceMuted ? (
              <VolumeX className="h-3 w-3" aria-hidden />
            ) : (
              <Volume2 className="h-3 w-3" aria-hidden />
            )}
          </button>
          {chat.messages.length > 1 && (
            <button
              type="button"
              onClick={chat.clearChat}
              aria-label={t.aria.clearChat}
              title={t.aria.clearChat}
              className="text-[9px] text-muted-foreground hover:text-foreground"
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {/* ── Transcript ────────────────────────────────────────────────── */}
      <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto py-1.5 px-0.5 aria-scroll">
        {chat.messages.map((m, idx) => {
          const isLastAria = m.role === "aria" && idx === chat.messages.length - 1;
          return (
            <AriaBubble
              key={m.id}
              message={m}
              isLastAria={isLastAria}
              onReplayAudio={voice.playAudio}
            />
          );
        })}

        {pendingConsent && (
          <ConsentDialog
            onAccept={() => { chat.grantConsent(); setPendingConsent(false); }}
            onDecline={() => { chat.declineConsent(); setPendingConsent(false); }}
          />
        )}

        {showBooking && (
          <BookingFlow
            language={chat.language}
            consentGiven={chat.consentGiven}
            onGrantConsent={chat.grantConsent}
            onClose={() => setShowBooking(false)}
            onBooked={(msg) => chat.pushAriaMessage(msg)}
          />
        )}

        {showVoiceBooking && (
          <VoiceBookingPanel
            language={chat.language === "hi" ? "hi" : "en"}
            onCancel={() => setShowVoiceBooking(false)}
            onSwitchToForm={() => {
              // M19 fallback path — after 3 mis-extractions the panel
              // pops the manual form. Voice panel closes, form panel
              // opens, voice slots are discarded (the form's
              // user-friendly dropdowns are a different mental model).
              setShowVoiceBooking(false);
              setShowBooking(true);
            }}
            onBooked={(msg) => {
              chat.pushAriaMessage(msg);
              // Leave the success state visible for 4 s so the patient
              // can see + hear the confirmation, then dismiss.
              window.setTimeout(() => setShowVoiceBooking(false), 4000);
            }}
            onSpeak={(text, onEnded, interrupt) => {
              // Speak via the shared browser-TTS queue in `useAriaVoice`,
              // honouring the user's global mute preference.
              //
              // M20 — the panel marks the FIRST utterance of each turn
              // with `interrupt: true`, which flushes any stale queued
              // speech from the previous turn (the "Aria keeps repeating
              // old prompts" bug), while the follow-up prompt of the SAME
              // turn queues behind the ack so "Got it — Cardiology" still
              // plays in full before "Which city?" starts (the M19.1
              // behaviour, kept). Identical already-queued text is deduped
              // inside `speakText`.
              //
              // Phase 3 — `onEnded` drives the panel's hands-free mic
              // auto-restart. It must fire even when we bail out early
              // (muted / unsupported), or the mic would never come back
              // on and the patient would be stuck with no visible mic
              // activity and no prompt. `speakText` handles the
              // unsupported case; cancelled speech intentionally does NOT
              // fire it (stop must stay stopped).
              if (chat.voiceMuted) { onEnded?.(); return; }
              voice.speakText(text, { onEnded, interrupt });
            }}
          />
        )}

        {showManageBooking && (
          <ManageBookingFlow
            language={chat.language}
            onClose={() => setShowManageBooking(false)}
            onDone={(msg) => chat.pushAriaMessage(msg)}
          />
        )}

        {chat.isLoading && !pendingConsent && !showBooking && (
          <div className="flex items-center gap-1.5 px-3 py-1.5 text-[11px] text-muted-foreground">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
            {t.aria.thinking}
          </div>
        )}
      </div>

      {/* ── Quick-action chip row ─────────────────────────────────────── */}
      {/* Phase 4 — same near-solid, no-own-blur treatment as the sub-header. */}
      <div className="px-2.5 py-1 flex flex-wrap gap-1 border-t border-cyan-200/30 dark:border-cyan-800/30 bg-white/90 dark:bg-slate-900/90 shrink-0">
        <button
          type="button"
          onClick={() => {
            // Mutually exclusive with the voice panel — clicking the
            // form chip while voice is open closes voice and opens form.
            setShowVoiceBooking(false);
            setShowManageBooking(false);
            setShowBooking((v) => !v);
          }}
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold",
            "bg-gradient-to-r from-cyan-500/15 to-violet-500/15 text-cyan-700",
            "ring-1 ring-cyan-300/50 hover:from-cyan-500/25 hover:to-violet-500/25",
            "dark:text-cyan-300 transition-colors",
          )}
        >
          <CalendarClock className="h-2.5 w-2.5" aria-hidden />
          {t.aria.quickBook}
        </button>

        {/* New voice-booking entrypoint — large clear label so semi-
            literate patients can spot it without reading the form chip. */}
        <button
          type="button"
          onClick={() => {
            setShowBooking(false);
            setShowManageBooking(false);
            setShowVoiceBooking((v) => !v);
          }}
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold",
            "bg-gradient-to-r from-emerald-500/20 to-cyan-500/20 text-emerald-700",
            "ring-1 ring-emerald-300/50 hover:from-emerald-500/30 hover:to-cyan-500/30",
            "dark:text-emerald-300 transition-colors",
          )}
        >
          <MicIcon className="h-2.5 w-2.5" aria-hidden />
          {t.aria.booking.voice.startButton}
        </button>

        {/* Phase 2 — manage an existing booking (cancel/reschedule). */}
        <button
          type="button"
          onClick={() => {
            setShowBooking(false);
            setShowVoiceBooking(false);
            setShowManageBooking((v) => !v);
          }}
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold",
            "bg-gradient-to-r from-violet-500/15 to-fuchsia-500/15 text-violet-700",
            "ring-1 ring-violet-300/50 hover:from-violet-500/25 hover:to-fuchsia-500/25",
            "dark:text-violet-300 transition-colors",
          )}
        >
          <ClipboardList className="h-2.5 w-2.5" aria-hidden />
          {t.aria.booking.manage.chipLabel}
        </button>
      </div>

      {/* ── Input bar — very compact for the 240px panel ────────────────
          Phase 4 — this is the most-interacted-with band (typing, mic,
          send), so it goes fully solid rather than just near-solid: best
          contrast for the actual input text, zero ambiguity about where
          to tap. */}
      <form
        onSubmit={(e) => { e.preventDefault(); void handleSend(); }}
        className="flex items-center gap-1 px-1.5 py-1.5 border-t border-cyan-200/30 dark:border-cyan-800/30 bg-white dark:bg-slate-900 shrink-0"
      >
        <AriaVoiceButton
          isListening={voice.isListening}
          isSupported={voice.isSupported}
          onClick={voice.isListening ? voice.stopListening : voice.startListening}
          ariaLabel={voice.isListening ? t.aria.stopListening : t.aria.startListening}
        />
        <Input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={voice.isListening ? t.aria.listening : "Message…"}
          maxLength={500}
          disabled={chat.isLoading}
          className="flex-1 min-w-0 h-7 text-[11px] px-2 bg-white dark:bg-slate-800 border-cyan-200/50 focus-visible:ring-cyan-400"
        />
        <Button
          type="submit"
          size="icon"
          aria-label={t.aria.send}
          disabled={!input.trim() || chat.isLoading}
          className="h-7 w-7 shrink-0 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 shadow-md shadow-cyan-500/30"
        >
          <Send className="h-3 w-3" aria-hidden />
        </Button>
      </form>

      {/* Scroll styling — thin cyan thumb to match the panel chrome */}
      <style jsx>{`
        .aria-scroll { scrollbar-width: thin; scrollbar-color: rgba(34,211,238,0.4) transparent; }
        .aria-scroll::-webkit-scrollbar { width: 5px; }
        .aria-scroll::-webkit-scrollbar-thumb { background: rgba(34,211,238,0.4); border-radius: 9999px; }
        .aria-scroll::-webkit-scrollbar-track { background: transparent; }
      `}</style>
    </div>
  );
}
