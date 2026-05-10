"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, RefreshCw, AlertCircle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { streamSSE } from "@/lib/utils/sse";
import { Button } from "@/components/ui/button";
import { doctorAiApi, type AIBriefEvent } from "@/lib/api";
import { AIStatusBadge } from "./AIStatusBadge";

interface PatientBriefStreamProps {
  patientId: string;
  chiefComplaint?: string;
}

/**
 * Streams the AI patient brief over SSE the moment the canvas opens.
 *
 * — Cancellation-safe: aborts on unmount or when patientId changes.
 * — Idempotent: clicking "Regenerate" re-runs the stream.
 * — Read-only: this is context for the doctor, never persisted.
 */
export function PatientBriefStream({ patientId, chiefComplaint }: PatientBriefStreamProps) {
  const { t } = useI18n();
  const [content, setContent] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const run = useCallback(() => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setContent("");
    setError("");
    setStreaming(true);

    streamSSE<AIBriefEvent>(
      doctorAiApi.briefUrl,
      { patient_id: patientId, chief_complaint: chiefComplaint },
      (ev) => {
        if (ev.type === "token") {
          setContent((prev) => prev + ev.content);
        } else if (ev.type === "error") {
          setError(ev.message || t.doctor.ai.brief.error);
        } else if (ev.type === "done") {
          setStreaming(false);
        }
      },
      ctrl.signal
    ).catch((err) => {
      if ((err as Error).name !== "AbortError") {
        setError(t.doctor.ai.brief.error);
      }
      setStreaming(false);
    });
  }, [patientId, chiefComplaint, t.doctor.ai.brief.error]);

  useEffect(() => {
    run();
    return () => abortRef.current?.abort();
  }, [run]);

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <AIStatusBadge variant="subtle" />
        <Button
          variant="ghost"
          size="sm"
          onClick={run}
          disabled={streaming}
          className="h-7 text-[11px] gap-1"
        >
          {streaming ? (
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
          ) : (
            <RefreshCw className="h-3 w-3" aria-hidden />
          )}
          {t.doctor.ai.brief.regenerate}
        </Button>
      </div>

      {error ? (
        <p className="text-xs text-destructive flex items-center gap-1.5">
          <AlertCircle className="h-3.5 w-3.5" aria-hidden />
          {error}
        </p>
      ) : !content && streaming ? (
        <p className="text-xs text-muted-foreground inline-flex items-center gap-1.5">
          <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
          {t.doctor.ai.brief.loading}
        </p>
      ) : (
        <div
          className="text-xs leading-relaxed whitespace-pre-wrap text-foreground/90"
          aria-live="polite"
        >
          {content}
          {streaming && (
            <span
              className="typing-cursor inline-block align-baseline ml-0.5"
              aria-hidden
            />
          )}
        </div>
      )}

      <p className="text-[10px] text-muted-foreground italic">
        {t.doctor.ai.brief.noteForDoctor}
      </p>
    </div>
  );
}
