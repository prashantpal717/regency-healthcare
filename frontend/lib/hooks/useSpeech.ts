"use client";

/**
 * useSpeech — bimodal voice I/O for the analytics chat (Web Speech API).
 *
 * STT: one-shot SpeechRecognition (`hi-IN` / `en-IN` from the active app
 * language) — press the mic, speak, the final transcript is handed to the
 * caller. TTS: `speechSynthesis` reads an answer aloud when the voice toggle
 * is on.
 *
 * Why browser-native instead of a server pipeline: zero dependencies, zero
 * cloud, and near-zero latency (no audio round-trip) — which matches the
 * MVP's local-only constraint. The repo's server-side alternative
 * (`backend/app/aria/tts.py`, OpenAI tts-1 → base64 MP3) remains available
 * for production voices once a key/provider decision is made.
 *
 * Both features degrade gracefully: `sttSupported` / `ttsSupported` are false
 * on browsers without the APIs and the UI simply hides the controls.
 */

import { useCallback, useEffect, useRef, useState } from "react";

/** Minimal typings — lib.dom omits the (webkit-prefixed) SpeechRecognition. */
interface SpeechRecognitionResultEvent {
  results: ArrayLike<ArrayLike<{ transcript: string }>>;
}
interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: SpeechRecognitionResultEvent) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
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

export function useSpeech(isHindi: boolean): {
  sttSupported: boolean;
  ttsSupported: boolean;
  listening: boolean;
  startListening: (onFinal: (transcript: string) => void) => void;
  stopListening: () => void;
  speak: (text: string) => void;
  stopSpeaking: () => void;
} {
  const [listening, setListening] = useState(false);
  const [sttSupported, setSttSupported] = useState(false);
  const [ttsSupported, setTtsSupported] = useState(false);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const lang = isHindi ? "hi-IN" : "en-IN";

  // Feature-detect on mount only (SSR-safe).
  useEffect(() => {
    setSttSupported(getRecognitionCtor() !== null);
    setTtsSupported(typeof window !== "undefined" && "speechSynthesis" in window);
  }, []);

  const stopListening = useCallback(() => {
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    setListening(false);
  }, []);

  const startListening = useCallback(
    (onFinal: (transcript: string) => void) => {
      const Ctor = getRecognitionCtor();
      if (!Ctor || recognitionRef.current) return;
      const rec = new Ctor();
      rec.lang = lang;
      rec.continuous = false;
      rec.interimResults = false;
      rec.onresult = (e) => {
        const transcript = Array.from({ length: e.results.length }, (_, i) => e.results[i][0].transcript)
          .join(" ")
          .trim();
        if (transcript) onFinal(transcript);
      };
      rec.onend = () => {
        recognitionRef.current = null;
        setListening(false);
      };
      rec.onerror = () => {
        recognitionRef.current = null;
        setListening(false);
      };
      recognitionRef.current = rec;
      setListening(true);
      rec.start();
    },
    [lang],
  );

  const speak = useCallback(
    (text: string) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
      window.speechSynthesis.cancel(); // never overlap two answers
      // Bullets/newlines read awkwardly — flatten to sentence pauses.
      const clean = text.replace(/[•·]/g, "").replace(/\n+/g, ". ");
      const utterance = new SpeechSynthesisUtterance(clean);
      utterance.lang = lang;
      utterance.rate = 1.0;
      window.speechSynthesis.speak(utterance);
    },
    [lang],
  );

  const stopSpeaking = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }, []);

  // Cleanup on unmount: never leave the mic or the voice running.
  useEffect(() => () => {
    recognitionRef.current?.abort();
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }, []);

  return { sttSupported, ttsSupported, listening, startListening, stopListening, speak, stopSpeaking };
}
