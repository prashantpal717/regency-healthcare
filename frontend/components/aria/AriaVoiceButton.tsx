"use client";

/**
 * AriaVoiceButton — compact mic toggle for the chat input row.
 *
 * Hidden entirely when the browser doesn't expose SpeechRecognition
 * (Firefox, older Safari). Active state pulses red so the user has an
 * unmistakable signal that recording is live.
 */

import { Mic, MicOff } from "lucide-react";
import { cn } from "@/lib/utils";

export function AriaVoiceButton({
  isListening,
  isSupported,
  onClick,
  ariaLabel,
}: {
  isListening: boolean;
  isSupported: boolean;
  onClick: () => void;
  ariaLabel: string;
}) {
  if (!isSupported) return null;

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={ariaLabel}
      aria-pressed={isListening}
      className={cn(
        "h-8 w-8 inline-flex items-center justify-center rounded-full shrink-0",
        "transition-all duration-200",
        isListening
          ? "bg-rose-500 text-white shadow-md shadow-rose-500/40 motion-safe:animate-pulse"
          : "bg-cyan-50 text-cyan-700 hover:bg-cyan-100 dark:bg-cyan-950/40 dark:text-cyan-300",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500",
      )}
    >
      {isListening ? (
        <MicOff className="h-3.5 w-3.5" aria-hidden />
      ) : (
        <Mic className="h-3.5 w-3.5" aria-hidden />
      )}
    </button>
  );
}
