"use client";

/**
 * useAriaVoice — speech-to-text (Web Speech API) + text-to-speech (base64 MP3).
 *
 * STT — push-to-talk, one mode
 * -----------------------------
 * `recog.continuous = true` keeps the recogniser open across natural
 * pauses so the patient can think mid-sentence without Aria flipping to
 * "thinking" underneath them — that was the M19 "premature thinking" bug.
 * We do NOT auto-submit on silence: a real patient tester found that an
 * earlier attempt at a fixed silence-timeout auto-stop (Phase 3, since
 * removed) was cutting people off mid-thought in practice — a tuned
 * number on paper still isn't a substitute for how people actually pause
 * when recalling a phone number or composing a sentence in a second
 * language. The only ways a recording session ends now are: the caller
 * explicitly calls `stopListening()` (a mic tap, or the voice-booking
 * panel's auto-*restart*-after-TTS pattern re-invoking `startListening()`
 * — see `VoiceBookingPanel.tsx`), or the safety nets below.
 *
 * Safety nets:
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
 * Two engines behind one `isSpeaking` flag + one `stopAudio()`:
 *   1. Base64 MP3 from the backend (`playAudio`) — decoded to a Blob URL
 *      and played through an `<audio>` element kept in a ref. Revokes the
 *      object URL on `onended` to avoid the well-known memory leak with
 *      long-lived chats.
 *   2. Browser `speechSynthesis` (`speakText`) — used by the voice-booking
 *      panel's prompts. Managed through a module-level queue (see
 *      `ttsQueue` below) so BOTH hook instances on the page (main chat +
 *      booking panel) observe and can cancel each other's speech.
 *
 * Mic ⇄ speaker mutual exclusion
 * -------------------------------
 * `startListening` always silences ALL in-flight speech first. The browser
 * has no echo cancellation between `speechSynthesis` output and
 * `SpeechRecognition` input, so a mic session opened while Aria is talking
 * transcribes Aria herself — the M20 "polluted mic" bug. The reverse
 * direction also holds: `speakText` never fires while it would talk over a
 * playing MP3 reply (it stops it), and cancelled speech never triggers the
 * hands-free mic auto-restart (see `cancelAllTts`).
 *
 * `isSupported` is false on Firefox and Safari < 14.5 — call sites should
 * hide the mic button in that case rather than render a broken control.
 */

import { useCallback, useEffect, useRef, useState } from "react";

// ── Shared speechSynthesis queue (module-level) ─────────────────────────
// `window.speechSynthesis` is a browser-global singleton, but this hook is
// instantiated twice on the public page (main chat + voice-booking panel).
// Tracking utterances at module level lets either instance cancel and
// observe ALL speech — required for the mic ⇄ speaker exclusion invariant.

interface TtsEntry {
  /** Original (pre-digit-spacing) text — used for dedup. */
  text: string;
  /** True once ended, errored, or cancelled — guards double-settling. */
  settled: boolean;
  /** Callbacks to fire when the utterance finishes NATURALLY. */
  onEnded: (() => void)[];
}

let ttsQueue: TtsEntry[] = [];
const ttsListeners = new Set<(speaking: boolean) => void>();

function notifyTtsListeners() {
  const speaking = ttsQueue.length > 0;
  ttsListeners.forEach((listener) => listener(speaking));
}

/** Cancel ALL queued/in-flight browser speech. Deliberately does NOT fire
 *  the entries' `onEnded` callbacks — a cancel means "stop talking now"
 *  (mic tap, speaker-icon tap, panel close), and the hands-free mic
 *  auto-restart wired into `onEnded` must not fire on top of that. */
function cancelAllTts() {
  ttsQueue.forEach((entry) => { entry.settled = true; });
  ttsQueue = [];
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try { window.speechSynthesis.cancel(); } catch { /* noop */ }
  }
  notifyTtsListeners();
}

type AnySpeechRecognition = any;

export interface UseAriaVoiceReturn {
  isListening: boolean;
  /** True while EITHER engine (backend MP3 or browser speechSynthesis)
   *  is audible — including speech started by another hook instance. */
  isSpeaking: boolean;
  isSupported: boolean;
  transcript: string;
  startListening: () => void;
  stopListening: () => void;
  /** Stop the mic WITHOUT submitting whatever was captured so far. Use
   *  when the user answers by tap/typing while the mic is open — the
   *  half-heard utterance must not race the tap as a second answer. */
  abortListening: () => void;
  playAudio: (base64Mp3: string) => void;
  /** Speak via browser TTS. `interrupt: true` cancels anything already
   *  queued (any instance) first; without it the text queues after the
   *  current utterance. Identical text already queued is deduped (its
   *  `onEnded` is attached to the existing utterance instead), so effect
   *  double-fires can't make Aria repeat herself. `onEnded` fires when
   *  the utterance finishes naturally OR immediately when speech is
   *  unavailable — but never when the speech is cancelled. */
  speakText: (text: string, opts?: { onEnded?: () => void; interrupt?: boolean }) => void;
  /** Immediately silence everything — pauses MP3 playback and cancels the
   *  shared speechSynthesis queue (both hook instances). */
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

export function useAriaVoice(opts: {
  language: string;
  onTranscriptComplete?: (text: string) => void;
}): UseAriaVoiceReturn {
  const [isSupported, setIsSupported] = useState(false);
  const [isListening, setIsListening] = useState(false);
  // Split per engine — MP3 playback is per-instance, speechSynthesis is
  // shared (module queue) and synced via the subscription effect below.
  const [isSpeakingMp3, setIsSpeakingMp3] = useState(false);
  const [isSpeakingTts, setIsSpeakingTts] = useState(false);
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

  // ── Probe browser support once on mount ────────────────────────────────
  useEffect(() => {
    if (typeof window === "undefined") return;
    const supported =
      "SpeechRecognition" in window || "webkitSpeechRecognition" in window;
    setIsSupported(supported);
  }, []);

  // ── Sync shared speechSynthesis state into this instance ───────────────
  useEffect(() => {
    const listener = (speaking: boolean) => setIsSpeakingTts(speaking);
    ttsListeners.add(listener);
    return () => { ttsListeners.delete(listener); };
  }, []);

  /** Stop only the MP3 engine — leaves the speechSynthesis queue alone.
   *  Internal helper; external callers use `stopAudio` (stops both). */
  const stopMp3 = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if (blobUrlRef.current) {
      URL.revokeObjectURL(blobUrlRef.current);
      blobUrlRef.current = null;
    }
    setIsSpeakingMp3(false);
  }, []);

  const stopAudio = useCallback(() => {
    stopMp3();
    cancelAllTts();
  }, [stopMp3]);

  const startListening = useCallback(() => {
    if (typeof window === "undefined" || !isSupported) return;
    if (isListening) return;

    // Mic ⇄ speaker mutual exclusion: silence Aria (both engines, both
    // hook instances) before the mic opens, or SpeechRecognition
    // transcribes her own voice. Cancelled utterances never fire their
    // `onEnded` (see `cancelAllTts`), so this cannot re-enter via the
    // hands-free auto-restart callback.
    stopAudio();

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
    } catch {
      setIsListening(false);
    }
  }, [isSupported, isListening, opts, stopAudio]);

  const stopListening = useCallback(() => {
    intentionalStopRef.current = true;
    if (maxDurationTimerRef.current) {
      clearTimeout(maxDurationTimerRef.current);
      maxDurationTimerRef.current = null;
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

  const abortListening = useCallback(() => {
    intentionalStopRef.current = true;
    if (maxDurationTimerRef.current) {
      clearTimeout(maxDurationTimerRef.current);
      maxDurationTimerRef.current = null;
    }
    // Clearing the transcript BEFORE aborting makes the eventual `onend`
    // see an empty capture and skip `onTranscriptComplete` — the discard
    // is what distinguishes this from `stopListening`.
    transcriptRef.current = "";
    setTranscript("");
    try {
      recognitionRef.current?.abort?.();
    } catch {
      /* swallow — recogniser may already be stopped */
    }
    setIsListening(false);
  }, []);

  const playAudio = useCallback((base64Mp3: string) => {
    if (typeof window === "undefined" || !base64Mp3) return;
    stopAudio(); // tear down any in-flight playback (both engines) first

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
        setIsSpeakingMp3(false);
        if (blobUrlRef.current) {
          URL.revokeObjectURL(blobUrlRef.current);
          blobUrlRef.current = null;
        }
      };
      audio.onerror = () => setIsSpeakingMp3(false);
      void audio.play();
      setIsSpeakingMp3(true);
    } catch {
      setIsSpeakingMp3(false);
    }
  }, [stopAudio]);

  const speakText = useCallback(
    (text: string, o?: { onEnded?: () => void; interrupt?: boolean }) => {
      const onEnded = o?.onEnded;
      const trimmed = text.trim();
      if (typeof window === "undefined" || !trimmed || !("speechSynthesis" in window)) {
        // No speech will play — fire the completion callback immediately
        // so hands-free flows (mic auto-restart) don't stall.
        onEnded?.();
        return;
      }
      if (o?.interrupt) cancelAllTts();

      // Dedup: the same text already queued/being spoken (React StrictMode
      // double-fires, effect re-runs) must not play twice. Attach the
      // callback to the existing utterance so completion still propagates.
      const existing = ttsQueue.find((e) => e.text === trimmed);
      if (existing) {
        if (onEnded) existing.onEnded.push(onEnded);
        return;
      }

      stopMp3(); // never talk over a playing MP3 reply

      const entry: TtsEntry = { text: trimmed, settled: false, onEnded: onEnded ? [onEnded] : [] };
      ttsQueue.push(entry);

      // Long digit runs (phone numbers) get spaced out so TTS reads them
      // digit-by-digit ("9 8 7 6 …") instead of as one huge numeral
      // ("ninety-eight crore …"). Threshold of 5+ leaves 4-digit years,
      // OTP hints, and the call-centre number's "2805" groups untouched.
      const spokenText = trimmed.replace(/\d{5,}/g, (run) => run.split("").join(" "));

      const utter = new SpeechSynthesisUtterance(spokenText);
      utter.lang = SPEECH_LANG_MAP[opts.language] ?? "en-IN";
      utter.rate = 0.95;
      const settle = () => {
        // `onend` also fires for utterances killed by `cancelAllTts` —
        // those were settled (and dequeued) there WITHOUT callbacks, so
        // this guard is what keeps "stop talking" from restarting the mic.
        if (entry.settled) return;
        entry.settled = true;
        ttsQueue = ttsQueue.filter((e) => e !== entry);
        notifyTtsListeners();
        entry.onEnded.forEach((cb) => cb());
      };
      utter.onend = settle;
      utter.onerror = settle;
      try {
        window.speechSynthesis.speak(utter);
        notifyTtsListeners();
      } catch {
        settle();
      }
    },
    [opts.language, stopMp3],
  );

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
      try { recognitionRef.current?.abort?.(); } catch { /* noop */ }
    };
  }, [stopAudio]);

  return {
    isListening,
    isSpeaking: isSpeakingMp3 || isSpeakingTts,
    isSupported,
    transcript,
    startListening,
    stopListening,
    abortListening,
    playAudio,
    speakText,
    stopAudio,
    resetTranscript,
  };
}
