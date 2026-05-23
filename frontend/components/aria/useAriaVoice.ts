"use client";

/**
 * useAriaVoice — speech-to-text (Web Speech API) + text-to-speech (base64 MP3).
 *
 * STT
 * ----
 * Uses the browser's SpeechRecognition API. Auto-submits the transcript
 * when the speech recogniser fires `onend` with non-empty text — so a
 * single mic tap covers the whole "press → talk → wait → done" loop.
 *
 * TTS
 * ----
 * Decodes the base64 MP3 emitted by the backend into a Blob URL and plays
 * it through an `<audio>` element kept in a ref. Revokes the object URL on
 * `onended` to avoid the well-known memory leak with long-lived chats.
 *
 * `isSupported` is false on Firefox and Safari < 14.5 — call sites should
 * hide the mic button in that case rather than render a broken control.
 */

import { useCallback, useEffect, useRef, useState } from "react";

type AnySpeechRecognition = any;

export interface UseAriaVoiceReturn {
  isListening: boolean;
  isSpeaking: boolean;
  isSupported: boolean;
  transcript: string;
  startListening: () => void;
  stopListening: () => void;
  playAudio: (base64Mp3: string) => void;
  stopAudio: () => void;
  resetTranscript: () => void;
}

const SPEECH_LANG_MAP: Record<string, string> = {
  en: "en-IN",
  hi: "hi-IN",
  ta: "ta-IN",
  te: "te-IN",
  bn: "bn-IN",
  mr: "mr-IN",
};

export function useAriaVoice(opts: {
  language: string;
  onTranscriptComplete?: (text: string) => void;
}): UseAriaVoiceReturn {
  const [isSupported, setIsSupported] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [transcript, setTranscript] = useState("");

  const recognitionRef = useRef<AnySpeechRecognition | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const blobUrlRef = useRef<string | null>(null);
  const transcriptRef = useRef("");

  // ── Probe browser support once on mount ────────────────────────────────
  useEffect(() => {
    if (typeof window === "undefined") return;
    const supported =
      "SpeechRecognition" in window || "webkitSpeechRecognition" in window;
    setIsSupported(supported);
  }, []);

  const startListening = useCallback(() => {
    if (typeof window === "undefined" || !isSupported) return;
    if (isListening) return;

    const SR: AnySpeechRecognition =
      (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;
    if (!SR) return;

    const recog = new SR();
    recog.lang = SPEECH_LANG_MAP[opts.language] ?? "en-IN";
    recog.interimResults = true;
    recog.continuous = false;

    transcriptRef.current = "";
    setTranscript("");

    recog.onresult = (event: any) => {
      let combined = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        combined += event.results[i][0].transcript;
      }
      transcriptRef.current = combined;
      setTranscript(combined);
    };

    recog.onend = () => {
      setIsListening(false);
      const final = transcriptRef.current.trim();
      if (final && opts.onTranscriptComplete) {
        opts.onTranscriptComplete(final);
      }
    };

    recog.onerror = () => {
      setIsListening(false);
    };

    recognitionRef.current = recog;
    setIsListening(true);
    try {
      recog.start();
    } catch {
      setIsListening(false);
    }
  }, [isSupported, isListening, opts]);

  const stopListening = useCallback(() => {
    try {
      recognitionRef.current?.stop();
    } catch {
      /* swallow — recogniser may already be stopped */
    }
    setIsListening(false);
  }, []);

  const stopAudio = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if (blobUrlRef.current) {
      URL.revokeObjectURL(blobUrlRef.current);
      blobUrlRef.current = null;
    }
    setIsSpeaking(false);
  }, []);

  const playAudio = useCallback((base64Mp3: string) => {
    if (typeof window === "undefined" || !base64Mp3) return;
    stopAudio(); // tear down any in-flight playback first

    try {
      const binary = atob(base64Mp3);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
      const blob = new Blob([bytes], { type: "audio/mpeg" });
      const url = URL.createObjectURL(blob);
      blobUrlRef.current = url;

      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        setIsSpeaking(false);
        if (blobUrlRef.current) {
          URL.revokeObjectURL(blobUrlRef.current);
          blobUrlRef.current = null;
        }
      };
      audio.onerror = () => setIsSpeaking(false);
      void audio.play();
      setIsSpeaking(true);
    } catch {
      setIsSpeaking(false);
    }
  }, [stopAudio]);

  const resetTranscript = useCallback(() => {
    transcriptRef.current = "";
    setTranscript("");
  }, []);

  // Cleanup any in-flight playback / recognition when the consumer unmounts.
  useEffect(() => {
    return () => {
      stopAudio();
      try { recognitionRef.current?.abort?.(); } catch { /* noop */ }
    };
  }, [stopAudio]);

  return {
    isListening,
    isSpeaking,
    isSupported,
    transcript,
    startListening,
    stopListening,
    playAudio,
    stopAudio,
    resetTranscript,
  };
}
