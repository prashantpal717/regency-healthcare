/**
 * Voice dictation control for the SOAP editor (Web Speech API).
 *
 * Uses the browser-native `SpeechRecognition` interface (or its
 * `webkitSpeechRecognition` vendor prefix on Chromium-derived browsers).
 * No external service, no API key, no costs — but support is uneven, so
 * the component renders a graceful "not supported" notice on browsers
 * that lack the API (notably Firefox without the extension).
 *
 * UX
 * --
 * 1. Doctor picks a target SOAP section from the dropdown
 *    (Subjective / Objective / Assessment / Plan).
 * 2. Clicks the green "Start dictation" button → recognition begins
 *    (`continuous=true`, `interimResults=false` so only finalised
 *    chunks fire `onresult`).
 * 3. Each final transcript chunk is appended to the chosen section via
 *    the `onTranscript` callback. The parent (`SOAPEditor`) joins
 *    chunks with a single space.
 * 4. The red "Stop dictation" button (or natural end-of-stream) ends
 *    recognition.
 *
 * Recognition language is fixed to `en-IN` — change here if the team
 * wants to dictate in Hindi (`hi-IN`).
 */

"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, MicOff, AlertCircle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import type { SoapField } from "./types";

interface VoiceDictationProps {
  onTranscript: (field: SoapField, text: string) => void;
}

interface SpeechRecognitionResult {
  0: { transcript: string };
  isFinal: boolean;
}

interface SpeechRecognitionEvent extends Event {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResult>;
}

interface SpeechRecognition extends EventTarget {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  start: () => void;
  stop: () => void;
  onresult: ((e: SpeechRecognitionEvent) => void) | null;
  onerror: ((e: Event) => void) | null;
  onend: (() => void) | null;
}

declare global {
  interface Window {
    SpeechRecognition?: new () => SpeechRecognition;
    webkitSpeechRecognition?: new () => SpeechRecognition;
  }
}

export function VoiceDictation({ onTranscript }: VoiceDictationProps) {
  const { t } = useI18n();
  const [field, setField] = useState<SoapField>("subjective");
  const [listening, setListening] = useState(false);
  const [supported, setSupported] = useState(true);
  const recognitionRef = useRef<SpeechRecognition | null>(null);

  useEffect(() => {
    const Ctor =
      typeof window !== "undefined"
        ? window.SpeechRecognition ?? window.webkitSpeechRecognition
        : null;
    if (!Ctor) {
      setSupported(false);
      return;
    }
    const recognition = new Ctor();
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.lang = "en-IN";
    recognitionRef.current = recognition;
    return () => {
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      try { recognition.stop(); } catch { /* no-op */ }
    };
  }, []);

  function start() {
    const r = recognitionRef.current;
    if (!r) return;
    r.onresult = (e) => {
      let chunk = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) chunk += res[0].transcript;
      }
      const trimmed = chunk.trim();
      if (trimmed) onTranscript(field, trimmed);
    };
    r.onerror = () => setListening(false);
    r.onend   = () => setListening(false);
    try {
      r.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  }

  function stop() {
    recognitionRef.current?.stop();
    setListening(false);
  }

  if (!supported) {
    return (
      <p className="text-xs text-muted-foreground inline-flex items-center gap-1.5">
        <AlertCircle className="h-3.5 w-3.5 text-amber-500" aria-hidden />
        {t.doctor.notes.input.voiceUnsupported}
      </p>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-xs text-muted-foreground">
        {t.doctor.notes.input.voiceTarget}:
      </span>
      <Select value={field} onValueChange={(v) => setField(v as SoapField)} disabled={listening}>
        <SelectTrigger className="h-8 w-32 text-xs">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {(["subjective", "objective", "assessment", "plan"] as SoapField[]).map((f) => (
            <SelectItem key={f} value={f} className="text-xs">
              {t.doctor.notes.sections[f]}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      {listening ? (
        <Button size="sm" variant="destructive" onClick={stop} className="h-8 gap-1.5">
          <MicOff className="h-3.5 w-3.5" aria-hidden />
          {t.doctor.notes.input.voiceStop}
        </Button>
      ) : (
        <Button size="sm" onClick={start} className="h-8 gap-1.5 bg-emerald-600 hover:bg-emerald-700">
          <Mic className="h-3.5 w-3.5" aria-hidden />
          {t.doctor.notes.input.voiceStart}
        </Button>
      )}

      {listening && (
        <span className="text-[11px] text-emerald-700 inline-flex items-center gap-1">
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-500 opacity-75 animate-ping" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
          </span>
          {t.doctor.notes.input.voiceListening}
        </span>
      )}
    </div>
  );
}
