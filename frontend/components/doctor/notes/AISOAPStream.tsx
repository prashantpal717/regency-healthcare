"use client";

import { useCallback, useRef, useState } from "react";
import { Loader2, Sparkles } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { streamSSE } from "@/lib/utils/sse";
import { doctorAiApi, type AISoapEvent, type AISoapPayload } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { AIOutputReview } from "./AIOutputReview";
import type { SoapField } from "./types";

interface AISOAPStreamProps {
  patientId: string;
  /** Called once the doctor accepts the AI draft — populates the SOAP editor. */
  onAccept: (soap: AISoapPayload) => void;
  /** Allows the parent to know the user discarded the AI suggestion. */
  onReject?: () => void;
}

const FIELDS: SoapField[] = ["subjective", "objective", "assessment", "plan"];

/**
 * AI tab inside the SOAP editor.
 *
 * Flow:
 *  1. Doctor pastes / dictates a transcript.
 *  2. Clicks "Generate SOAP" → opens SSE to /api/doctor/ai/soap-generate.
 *  3. Tokens stream into a live preview while a structured `soap` event
 *     populates the four fields when the model finishes.
 *  4. The output is wrapped in <AIOutputReview> — Accept / Reject controls
 *     enforce the HITL gate before any data is persisted.
 */
export function AISOAPStream({ patientId, onAccept, onReject }: AISOAPStreamProps) {
  const { t } = useI18n();

  const [transcript, setTranscript] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [streamedText, setStreamedText] = useState("");
  const [soap, setSoap] = useState<AISoapPayload | null>(null);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setStreaming(false);
    setStreamedText("");
    setSoap(null);
    setError("");
  }, []);

  const generate = useCallback(() => {
    if (!transcript.trim()) {
      setError(t.doctor.ai.soap.emptyTranscript);
      return;
    }

    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setStreamedText("");
    setSoap(null);
    setError("");
    setStreaming(true);

    streamSSE<AISoapEvent>(
      doctorAiApi.soapUrl,
      { patient_id: patientId, transcript: transcript.trim() },
      (ev) => {
        if (ev.type === "token") {
          setStreamedText((prev) => prev + ev.content);
        } else if (ev.type === "soap") {
          setSoap({
            subjective: ev.subjective,
            objective:  ev.objective,
            assessment: ev.assessment,
            plan:       ev.plan,
          });
        } else if (ev.type === "error") {
          setError(ev.message || "AI service unavailable.");
        } else if (ev.type === "done") {
          setStreaming(false);
        }
      },
      ctrl.signal
    ).catch((err) => {
      if ((err as Error).name !== "AbortError") {
        setError("Could not generate SOAP. Please try again.");
      }
      setStreaming(false);
    });
  }, [patientId, transcript, t.doctor.ai.soap.emptyTranscript]);

  const hasOutput = streamedText.length > 0 || soap !== null;

  return (
    <div className="space-y-3">
      {/* Transcript input */}
      <div className="space-y-1.5">
        <label className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          {t.doctor.ai.soap.prompt}
        </label>
        <Textarea
          value={transcript}
          onChange={(e) => setTranscript(e.target.value)}
          placeholder={t.doctor.ai.soap.promptPlaceholder}
          rows={3}
          className="resize-y text-sm"
          disabled={streaming}
        />
      </div>

      <div className="flex flex-wrap items-center gap-2 justify-between">
        <Button
          onClick={generate}
          disabled={streaming || !transcript.trim()}
          className="bg-primary hover:bg-primary/90"
          size="sm"
        >
          {streaming ? (
            <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />
          ) : (
            <Sparkles className="h-3.5 w-3.5 mr-1.5" aria-hidden />
          )}
          {streaming ? t.doctor.ai.soap.generating : t.doctor.ai.soap.generate}
        </Button>
        {hasOutput && !streaming && (
          <button
            type="button"
            onClick={reset}
            className="text-[11px] text-muted-foreground hover:text-foreground"
          >
            Clear
          </button>
        )}
      </div>

      {error && (
        <p className="text-xs text-destructive">{error}</p>
      )}

      {/* Live preview / structured review */}
      {hasOutput && (
        <AIOutputReview
          isStreaming={streaming}
          canAccept={!!soap}
          onAccept={() => {
            if (soap) {
              onAccept(soap);
              reset();
            }
          }}
          onReject={() => {
            reset();
            onReject?.();
          }}
          label="AI-generated SOAP Note"
        >
          {soap ? (
            <div className="grid gap-3 sm:grid-cols-2">
              {FIELDS.map((field) => (
                <div key={field} className="space-y-1">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                    {t.doctor.notes.sections[field]}
                  </p>
                  <p className="text-xs leading-relaxed whitespace-pre-wrap">
                    {soap[field]}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-1.5">
              <p className="text-[11px] text-primary font-medium">
                {t.doctor.ai.soap.streamingNotice}
              </p>
              <pre className="text-xs leading-relaxed whitespace-pre-wrap font-sans text-foreground/90">
                {streamedText}
                {streaming && (
                  <span className="typing-cursor inline-block align-baseline ml-0.5" aria-hidden />
                )}
              </pre>
            </div>
          )}
        </AIOutputReview>
      )}
    </div>
  );
}
