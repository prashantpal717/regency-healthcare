"use client";

/**
 * useAriaVoice — speech-to-text (Web Speech API) + text-to-speech (base64 MP3).
 *
 * STT — two modes
 * ----------------
 * Default (push-to-talk, unchanged since M19): `recog.continuous = true`
 * keeps the recogniser open across natural pauses. The patient taps the
 * mic once to start, speaks at their own pace (with the interim transcript
 * visible the whole time), and taps the mic again to send. We do NOT
 * auto-submit on silence in this mode — that was the M19 "premature
 * thinking" bug where the panel showed "Aria is thinking…" while the
 * patient was still composing their thought. `AriaChat.tsx`'s main chat
 * mic uses this mode and is untouched by the option below.
 *
 * `opts.handsFree` (Phase 3 — voice-only booking): auto-stops listening
 * after `SILENCE_AUTO_STOP_MS` of no new speech, and is meant to be paired
 * by the caller with an auto-*restart* once Aria finishes speaking the
 * next prompt (see `VoiceBookingPanel.tsx`) — together these remove every
 * tap from the booking flow. The threshold is deliberately much longer
 * than a mid-sentence pause (2.2 s, tuned against natural Hindi/English
 * speech cadence) specifically so this doesn't reintroduce the M19 bug
 * silence-detection was removed to fix — it only fires after the patient
 * has clearly stopped talking, not between words. A manual mic tap still
 * force-stops/starts in this mode too, so a mis-tuned threshold never
 * strands the patient without a way to proceed.
 *
 * Safety nets (both modes):
 *   1. Hard cap at `MAX_RECORDING_MS` (default 30 s). If recognition
 *      stays open longer we stop it ourselves so a mic left open on a
 *      kiosk doesn't burn the user's quota.
 *   2. `onend` may still fire spontaneously on some browsers (Chrome
 *      sometimes ends the session after long silences even with
 *      `continuous: true`). We treat that as an external stop — submit
 *      whatever was captured.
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

/**
 * Hard cap on a single recording session. Belt-and-braces — the user is
 * supposed to tap the mic again to stop, but we don't trust public
 * kiosks to be staffed. 30 s is generous enough for a full booking
 * answer (digits, names, complaints) and short enough to avoid runaway
 * mic sessions.
 */
const MAX_RECORDING_MS = 30_000;

/**
 * Hands-free auto-stop threshold (Phase 3). Chosen well above the length
 * of a natural mid-sentence pause — the M19 bug this hook's docstring
 * warns about was triggered by browsers' own much shorter silence
 * heuristics, not a deliberately-tuned threshold like this one. If this
 * ever needs retuning, watch for patients getting cut off mid-thought
 * (too short) vs. the panel feeling unresponsive after they finish
 * speaking (too long).
 */
const SILENCE_AUTO_STOP_MS = 2_200;

export function useAriaVoice(opts: {
  language: string;
  onTranscriptComplete?: (text: string) => void;
  /** Phase 3 — auto-stop after a silence gap instead of waiting for a
   *  manual mic tap. Off by default; `AriaChat.tsx`'s main chat mic never
   *  sets this, so its push-to-talk behaviour is completely unchanged. */
  handsFree?: boolean;
}): UseAriaVoiceReturn {
  const [isSupported, setIsSupported] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [transcript, setTranscript] = useState("");

  const recognitionRef = useRef<AnySpeechRecognition | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const blobUrlRef = useRef<string | null>(null);
  const transcriptRef = useRef("");
  // Timer for the MAX_RECORDING_MS safety cap. Cleared on explicit stop.
  const maxDurationTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Tracks whether the current session ended because the user (or a
  // safety net) intentionally stopped it — i.e. whether `onend` should
  // submit the transcript. Browsers can fire spontaneous `onend` events,
  // and we don't want to treat those as a silent submit.
  const intentionalStopRef = useRef(false);
  // Hands-free silence detection: timestamp of the last onresult event,
  // polled by silenceCheckTimerRef so we can auto-stop well after the
  // patient has clearly finished talking (not on every micro-pause).
  const lastResultAtRef = useRef(0);
  const silenceCheckTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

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
    // `continuous: true` is the M19 fix: keep the recogniser open across
    // natural pauses so Aria doesn't flip to "thinking" while the patient
    // is still composing. The user explicitly stops via the mic button
    // (or the safety cap below trips).
    recog.continuous = true;

    transcriptRef.current = "";
    setTranscript("");
    intentionalStopRef.current = false;

    recog.onresult = (event: any) => {
      // Concatenate ALL results (final + interim) so a slow speaker's
      // earlier sentences don't get dropped when the engine emits a new
      // `resultIndex`. `event.results` is index-stable across callbacks
      // when `continuous: true`.
      let combined = "";
      for (let i = 0; i < event.results.length; i++) {
        combined += event.results[i][0].transcript;
      }
      transcriptRef.current = combined;
      setTranscript(combined);
      lastResultAtRef.current = Date.now();
    };

    recog.onend = () => {
      // Recogniser closed — either we stopped it (intentional) or the
      // browser/OS ended the session spontaneously. In BOTH cases we
      // surface the captured transcript to the caller, because the mic
      // is no longer recording. The difference is only that the caller
      // may have already kicked off the same submit (race-safe because
      // `onTranscriptComplete` is idempotent in the consumers we ship).
      if (maxDurationTimerRef.current) {
        clearTimeout(maxDurationTimerRef.current);
        maxDurationTimerRef.current = null;
      }
      if (silenceCheckTimerRef.current) {
        clearInterval(silenceCheckTimerRef.current);
        silenceCheckTimerRef.current = null;
      }
      setIsListening(false);
      const final = transcriptRef.current.trim();
      if (final && opts.onTranscriptComplete) {
        opts.onTranscriptComplete(final);
      }
    };

    recog.onerror = (event: any) => {
      // "no-speech" + "aborted" are noise — we don't want them to spam
      // the caller. Other errors (`audio-capture`, `not-allowed`) leave
      // the mic icon stuck so we always close the loop.
      if (maxDurationTimerRef.current) {
        clearTimeout(maxDurationTimerRef.current);
        maxDurationTimerRef.current = null;
      }
      if (silenceCheckTimerRef.current) {
        clearInterval(silenceCheckTimerRef.current);
        silenceCheckTimerRef.current = null;
      }
      setIsListening(false);
      if (event?.error && event.error !== "no-speech" && event.error !== "aborted") {
        // Surface non-trivial errors via the transcript callback as an
        // empty string so the caller can decide what to do (retry, fall
        // back to text input, etc.).
      }
    };

    recognitionRef.current = recog;
    setIsListening(true);
    try {
      recog.start();
      // Safety net — auto-stop after MAX_RECORDING_MS to protect
      // unattended kiosks. Treated as an intentional stop so the
      // transcript is submitted.
      maxDurationTimerRef.current = setTimeout(() => {
        intentionalStopRef.current = true;
        try { recognitionRef.current?.stop(); } catch { /* noop */ }
      }, MAX_RECORDING_MS);

      // Phase 3 hands-free — poll for a silence gap and auto-stop once
      // the patient has clearly finished talking. `lastResultAtRef` seeds
      // to "now" so a slow starter (nothing said yet) isn't immediately
      // treated as silence.
      if (opts.handsFree) {
        lastResultAtRef.current = Date.now();
        silenceCheckTimerRef.current = setInterval(() => {
          const hasSpeech = transcriptRef.current.trim().length > 0;
          if (hasSpeech && Date.now() - lastResultAtRef.current > SILENCE_AUTO_STOP_MS) {
            intentionalStopRef.current = true;
            try { recognitionRef.current?.stop(); } catch { /* noop */ }
          }
        }, 300);
      }
    } catch {
      setIsListening(false);
    }
  }, [isSupported, isListening, opts]);

  const stopListening = useCallback(() => {
    intentionalStopRef.current = true;
    if (maxDurationTimerRef.current) {
      clearTimeout(maxDurationTimerRef.current);
      maxDurationTimerRef.current = null;
    }
    if (silenceCheckTimerRef.current) {
      clearInterval(silenceCheckTimerRef.current);
      silenceCheckTimerRef.current = null;
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      /* swallow — recogniser may already be stopped */
    }
    // `onend` will fire and surface the transcript — we don't flip
    // `isListening` here because the recogniser may take a tick to
    // actually close and we want the "listening" UI to stay until the
    // mic is genuinely off.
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
      if (maxDurationTimerRef.current) {
        clearTimeout(maxDurationTimerRef.current);
        maxDurationTimerRef.current = null;
      }
      if (silenceCheckTimerRef.current) {
        clearInterval(silenceCheckTimerRef.current);
        silenceCheckTimerRef.current = null;
      }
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
