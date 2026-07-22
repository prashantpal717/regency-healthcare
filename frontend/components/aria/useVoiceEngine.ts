"use client";

/**
 * useVoiceEngine — browser speech in/out for the "Book by Voice" flow.
 *
 * Wraps the Web Speech API (`SpeechRecognition` + `speechSynthesis`) behind a
 * single explicit state machine so the rest of the voice booking UI never
 * touches the raw browser APIs. Engine choice is Web Speech API (owner
 * decision, MVP): free, on-device, no audio leaves the browser — which keeps
 * the DPDP "no PII to a third party for STT" promise structural.
 *
 * Key responsibilities:
 * - Expose exactly one `state`: `"idle" | "listening" | "speaking" |
 *   "unsupported"`. TTS and STT are never live at the same time.
 * - `listenOnce()` captures a SINGLE utterance (no continuous mode) so Aria
 *   can never hear its own prompt or pile up background noise.
 * - `speak()` hard-blocks the mic while Aria talks; `barge()` stops the TTS
 *   WITHOUT opening the mic, so tapping the speaker can never start an
 *   echo/feedback loop.
 *
 * Notes:
 * - Recognition/synthesis are absent on Safari/iOS. `supported === false`
 *   there; callers must render a full tap-only fallback (parity requirement).
 * - Language is `en-IN` / `hi-IN` — Indian English + Hindi voices.
 *
 * @module
 */

import { useCallback, useEffect, useRef, useState } from "react";

// ── Minimal Web Speech API typings ──────────────────────────────────────────
// The DOM lib ships no `SpeechRecognition` types (the spec is non-standard),
// so we declare just the surface this hook uses rather than pulling a dep.
interface SpeechRecognitionAlternativeLike {
  transcript: string;
  confidence: number;
}
interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
  isFinal: boolean;
}
interface SpeechRecognitionEventLike {
  results: { 0: SpeechRecognitionResultLike };
}
interface SpeechRecognitionErrorEventLike {
  error: string;
}
interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
}
type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/** Longest a single utterance may run before we force-stop (ms). */
const UTTERANCE_CAP_MS = 8000;

// Map an app language code to a BCP-47 recogniser/voice tag. Covers every
// language the Aria chat offers; anything unknown falls back to Indian English.
const LANG_TAG: Record<string, string> = {
  en: "en-IN", hi: "hi-IN", ta: "ta-IN", te: "te-IN", bn: "bn-IN", mr: "mr-IN",
};
function bcp47(language: string): string {
  return LANG_TAG[language] ?? "en-IN";
}

export type VoiceEngineState = "idle" | "listening" | "speaking" | "unsupported";

export interface UseVoiceEngineReturn {
  state: VoiceEngineState;
  supported: boolean;
  /** Last error code surfaced by recognition (e.g. `"no-speech"`), or null. */
  error: string | null;
  /** Speak `text`; resolves when playback ends. Hard-mutes the mic meanwhile. */
  speak: (text: string, language: string) => Promise<void>;
  /** Capture one utterance; resolves with the final transcript (or ""). */
  listenOnce: (language: string) => Promise<string>;
  /** Stop an in-flight capture (user tapped while listening). */
  stopListening: () => void;
  /** Stop TTS on a speaker-button tap. Does NOT open the mic (no echo loop). */
  barge: () => void;
  /** Tear everything down — call on unmount / flow close. */
  cancelAll: () => void;
}

/**
 * Speech engine for the voice booking flow.
 *
 * @returns A stable {@link UseVoiceEngineReturn} handle. All callbacks are
 *   referentially stable so effects depending on them don't re-run.
 */
export function useVoiceEngine(): UseVoiceEngineReturn {
  const [supported, setSupported] = useState(false);
  const [state, setState] = useState<VoiceEngineState>("unsupported");
  const [error, setError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const capTimerRef = useRef<number | null>(null);
  // Guards the "resolve exactly once" contract for a listen session, since
  // both `onresult`/`onend`/`onerror` and the cap timer can race to finish it.
  const settleRef = useRef<((transcript: string) => void) | null>(null);

  useEffect(() => {
    const hasStt = getRecognitionCtor() !== null;
    const hasTts = typeof window !== "undefined" && "speechSynthesis" in window;
    const ok = hasStt && hasTts;
    setSupported(ok);
    setState(ok ? "idle" : "unsupported");
  }, []);

  const clearCapTimer = useCallback(() => {
    if (capTimerRef.current !== null) {
      window.clearTimeout(capTimerRef.current);
      capTimerRef.current = null;
    }
  }, []);

  const finishListen = useCallback(
    (transcript: string) => {
      clearCapTimer();
      const settle = settleRef.current;
      settleRef.current = null;
      recognitionRef.current = null;
      setState((prev) => (prev === "listening" ? "idle" : prev));
      settle?.(transcript);
    },
    [clearCapTimer],
  );

  const speak = useCallback<UseVoiceEngineReturn["speak"]>((text, language) => {
    return new Promise<void>((resolve) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) {
        resolve();
        return;
      }
      // Never talk over an open mic — abort any capture first.
      recognitionRef.current?.abort();
      window.speechSynthesis.cancel();

      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = bcp47(language);
      utter.rate = 0.95; // a touch slower — the audience skews elderly
      const done = () => {
        setState((prev) => (prev === "speaking" ? "idle" : prev));
        resolve();
      };
      utter.onend = done;
      utter.onerror = done;
      setState("speaking");
      window.speechSynthesis.speak(utter);
    });
  }, []);

  const listenOnce = useCallback<UseVoiceEngineReturn["listenOnce"]>(
    (language) => {
      return new Promise<string>((resolve) => {
        const Ctor = getRecognitionCtor();
        if (!Ctor) {
          resolve("");
          return;
        }
        // A prior capture must never leak into this one.
        recognitionRef.current?.abort();
        window.speechSynthesis?.cancel();
        setError(null);
        settleRef.current = resolve;

        const recognition = new Ctor();
        recognition.lang = bcp47(language);
        recognition.continuous = false; // one utterance only — see module docs
        recognition.interimResults = false;
        recognition.maxAlternatives = 1;
        recognitionRef.current = recognition;

        recognition.onresult = (event) => {
          const transcript = event.results[0]?.[0]?.transcript ?? "";
          finishListen(transcript.trim());
        };
        recognition.onerror = (event) => {
          setError(event.error);
          finishListen("");
        };
        recognition.onend = () => {
          // Fires after result/error too; finishListen is idempotent via the
          // settle guard, so a bare end (silence) just resolves with "".
          if (settleRef.current) finishListen("");
        };

        setState("listening");
        try {
          recognition.start();
        } catch {
          finishListen("");
          return;
        }
        capTimerRef.current = window.setTimeout(() => {
          recognitionRef.current?.stop();
        }, UTTERANCE_CAP_MS);
      });
    },
    [finishListen],
  );

  const stopListening = useCallback(() => {
    recognitionRef.current?.stop();
  }, []);

  const barge = useCallback(() => {
    // Stop Aria talking, return to idle — deliberately does NOT start the mic.
    window.speechSynthesis?.cancel();
    setState((prev) => (prev === "speaking" ? "idle" : prev));
  }, []);

  const cancelAll = useCallback(() => {
    clearCapTimer();
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    settleRef.current = null;
    window.speechSynthesis?.cancel();
    setState((prev) => (prev === "unsupported" ? prev : "idle"));
  }, [clearCapTimer]);

  useEffect(() => cancelAll, [cancelAll]);

  return {
    state,
    supported,
    error,
    speak,
    listenOnce,
    stopListening,
    barge,
    cancelAll,
  };
}
