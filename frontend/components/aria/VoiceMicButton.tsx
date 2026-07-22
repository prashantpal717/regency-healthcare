"use client";

/**
 * VoiceMicButton — the one push-to-talk control for the voice booking flow.
 *
 * Renders exactly one of three states and routes a tap accordingly, encoding
 * the mic/speaker contract in a single place:
 * - `speaking`  → 🔊 pulsing; tap = barge-in (stops Aria, mic stays shut).
 * - `idle`      → 🎙️ "Tap to speak"; tap = capture one utterance.
 * - `listening` → 🎙️ pulsing "Tap to stop"; tap = end capture.
 *
 * There is no continuous-listening state by design — the mic only ever opens
 * on an explicit tap.
 *
 * Responsibilities:
 * - Present a large (≥56px) target with a clear text label for elderly users.
 * - Delegate the actual engine calls to the parent via `onListen` / `onStop`
 *   / `onBarge` so this component stays presentational.
 *
 * @remarks Hidden entirely when the browser lacks Web Speech support — the
 *   parent flow then relies on its always-present tap fallbacks.
 */

import { Mic, Square, Volume2 } from "lucide-react";

import { cn } from "@/lib/utils";
import type { VoiceEngineState } from "./useVoiceEngine";

/** Labels for {@link VoiceMicButton}, supplied from the i18n dictionary. */
export interface VoiceMicLabels {
  tapToSpeak: string;
  listening: string;
  tapToStop: string;
  speaking: string;
  tapToInterrupt: string;
}

interface VoiceMicButtonProps {
  state: VoiceEngineState;
  labels: VoiceMicLabels;
  /** Open the mic for one utterance (state === "idle"). */
  onListen: () => void;
  /** End an in-flight capture (state === "listening"). */
  onStop: () => void;
  /** Stop Aria's speech without opening the mic (state === "speaking"). */
  onBarge: () => void;
}

export function VoiceMicButton({
  state, labels, onListen, onStop, onBarge,
}: VoiceMicButtonProps) {
  if (state === "unsupported") return null;

  const isListening = state === "listening";
  const isSpeaking = state === "speaking";

  const handleTap = () => {
    if (isSpeaking) return onBarge();
    if (isListening) return onStop();
    return onListen();
  };

  const primaryLabel = isSpeaking ? labels.speaking : isListening ? labels.listening : labels.tapToSpeak;
  const hintLabel = isSpeaking ? labels.tapToInterrupt : isListening ? labels.tapToStop : "";
  const Icon = isSpeaking ? Volume2 : isListening ? Square : Mic;

  return (
    <div className="flex flex-col items-center gap-1 py-1">
      <button
        type="button"
        onClick={handleTap}
        aria-label={primaryLabel}
        aria-pressed={isListening}
        className={cn(
          "relative h-14 w-14 rounded-full flex items-center justify-center shrink-0",
          "text-white shadow-lg transition-colors focus-visible:outline-none",
          "focus-visible:ring-4 focus-visible:ring-cyan-400/40",
          isSpeaking
            ? "bg-gradient-to-br from-amber-500 to-orange-600 motion-safe:animate-pulse"
            : isListening
              ? "bg-gradient-to-br from-rose-500 to-red-600 motion-safe:animate-pulse"
              : "bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700",
        )}
      >
        {isListening && (
          <span
            aria-hidden
            className="absolute inset-0 rounded-full bg-rose-400/40 motion-safe:animate-ping"
          />
        )}
        <Icon className="h-6 w-6 relative z-10" aria-hidden />
      </button>
      <p className="text-[11px] font-semibold text-foreground leading-none">{primaryLabel}</p>
      {hintLabel && <p className="text-[9px] text-muted-foreground leading-none">{hintLabel}</p>}
    </div>
  );
}
