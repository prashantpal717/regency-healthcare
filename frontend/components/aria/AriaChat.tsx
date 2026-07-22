"use client";

/**
 * AriaChat — chat-panel body (everything inside the drawer).
 *
 * Three vertical bands inside a flex column:
 *   1. Sub-header   — status pill + language picker + clear-chat link.
 *   2. Transcript   — auto-scrolling list of bubbles + overlays (consent /
 *                     booking flow). Background is transparent so the
 *                     widget's mesh-gradient shows through.
 *   3. Input bar    — quick-book chip, text input, send button.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { Send, CalendarClock, Loader2, ClipboardList, Mic, Square } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

import { useAriaChat } from "./useAriaChat";
import { useVoiceEngine } from "./useVoiceEngine";
import { AriaBubble } from "./AriaBubble";
import { ConsentDialog } from "./ConsentDialog";
import { LanguageSelector } from "./LanguageSelector";
import { BookingFlow } from "./BookingFlow";
import { VoiceBookingFlow } from "./VoiceBookingFlow";
import { ManageBookingFlow } from "./ManageBookingFlow";

interface AriaChatProps {
  /** Greeting string for the current locale — pushed once on first mount. */
  greeting: string;
}

export function AriaChat({ greeting }: AriaChatProps) {
  const { t } = useI18n();
  const chat = useAriaChat();
  const voice = useVoiceEngine();

  const [input, setInput] = useState("");
  const [pendingConsent, setPendingConsent] = useState(false);
  const [showBooking, setShowBooking] = useState(false);
  const [showVoiceBooking, setShowVoiceBooking] = useState(false);
  const [showManageBooking, setShowManageBooking] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    chat.pushGreeting(greeting);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [greeting]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [chat.messages.length, pendingConsent, showBooking]);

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

  // Dictate into the input box (voice-to-text) using the chat's active
  // language. We fill the field rather than auto-send so the user can review
  // or edit a mis-heard message before sending. Tapping while listening stops.
  const handleMic = async () => {
    if (voice.state === "listening") {
      voice.stopListening();
      return;
    }
    const heard = await voice.listenOnce(chat.language);
    if (!heard) return;
    setInput((prev) => (prev ? `${prev} ${heard}` : heard).slice(0, 500));
    inputRef.current?.focus();
  };

  const ariaState = useMemo<"idle" | "thinking">(
    () => (chat.isLoading ? "thinking" : "idle"),
    [chat.isLoading],
  );

  const statusCopy = ariaState === "thinking" ? t.aria.thinking : t.aria.subtitle;

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between gap-1 px-2 py-1 border-b border-cyan-200/30 dark:border-cyan-800/30 bg-white/90 dark:bg-slate-900/90 shrink-0">
        <div className="flex items-center gap-1 min-w-0">
          <span
            className={cn(
              "inline-block h-1.5 w-1.5 rounded-full shrink-0",
              ariaState === "idle"
                ? "bg-emerald-500 motion-safe:animate-pulse"
                : "bg-amber-500 motion-safe:animate-pulse",
            )}
          />
          <span className="text-[9px] text-muted-foreground truncate">{statusCopy}</span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <LanguageSelector value={chat.language} onChange={chat.setLanguage} />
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

      <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto py-1.5 px-0.5 aria-scroll">
        {chat.messages.map((m, idx) => {
          const isLastAria = m.role === "aria" && idx === chat.messages.length - 1;
          return <AriaBubble key={m.id} message={m} isLastAria={isLastAria} />;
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
          <VoiceBookingFlow
            consentGiven={chat.consentGiven}
            onGrantConsent={chat.grantConsent}
            onClose={() => setShowVoiceBooking(false)}
            onBooked={(msg) => chat.pushAriaMessage(msg)}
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

      <div className="px-2.5 py-1 flex flex-wrap gap-1 border-t border-cyan-200/30 dark:border-cyan-800/30 bg-white/90 dark:bg-slate-900/90 shrink-0">
        <button
          type="button"
          onClick={() => {
            setShowManageBooking(false);
            setShowVoiceBooking(false);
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

        <button
          type="button"
          onClick={() => {
            setShowBooking(false);
            setShowManageBooking(false);
            setShowVoiceBooking((v) => !v);
          }}
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold",
            "bg-gradient-to-r from-emerald-500/15 to-cyan-500/15 text-emerald-700",
            "ring-1 ring-emerald-300/50 hover:from-emerald-500/25 hover:to-cyan-500/25",
            "dark:text-emerald-300 transition-colors",
          )}
        >
          <Mic className="h-2.5 w-2.5" aria-hidden />
          {t.aria.voiceBooking.chipLabel}
        </button>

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

      <form
        onSubmit={(e) => { e.preventDefault(); void handleSend(); }}
        className="flex items-center gap-1 px-1.5 py-1.5 border-t border-cyan-200/30 dark:border-cyan-800/30 bg-white dark:bg-slate-900 shrink-0"
      >
        <Input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Message…"
          maxLength={500}
          disabled={chat.isLoading}
          className="flex-1 min-w-0 h-7 text-[11px] px-2 bg-white dark:bg-slate-800 border-cyan-200/50 focus-visible:ring-cyan-400"
        />
        {voice.supported && (
          <Button
            type="button"
            size="icon"
            onClick={() => void handleMic()}
            disabled={chat.isLoading}
            aria-label={
              voice.state === "listening"
                ? t.aria.voiceBooking.mic.listening
                : t.aria.voiceBooking.mic.tapToSpeak
            }
            aria-pressed={voice.state === "listening"}
            className={cn(
              "h-7 w-7 shrink-0 transition-colors",
              voice.state === "listening"
                ? "bg-rose-500 hover:bg-rose-600 text-white motion-safe:animate-pulse"
                : "bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-700 dark:text-cyan-300",
            )}
          >
            {voice.state === "listening"
              ? <Square className="h-3 w-3" aria-hidden />
              : <Mic className="h-3 w-3" aria-hidden />}
          </Button>
        )}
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

      <style jsx>{`
        .aria-scroll { scrollbar-width: thin; scrollbar-color: rgba(34,211,238,0.4) transparent; }
        .aria-scroll::-webkit-scrollbar { width: 5px; }
        .aria-scroll::-webkit-scrollbar-thumb { background: rgba(34,211,238,0.4); border-radius: 9999px; }
        .aria-scroll::-webkit-scrollbar-track { background: transparent; }
      `}</style>
    </div>
  );
}
