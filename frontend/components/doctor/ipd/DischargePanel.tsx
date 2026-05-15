/**
 * Discharge panel — AI-assisted discharge summary authoring for IPD.
 *
 * Workflow (Phase 4 PRD)
 * ----------------------
 * 1. Doctor clicks "Generate Discharge Summary" → SSE to
 *    `/api/doctor/ai/discharge-summary` with the admission ID.
 * 2. Tokens stream into a live preview wrapped in `AIOutputReview`.
 * 3. On `done`, the parsed `discharge` event populates five editable
 *    sections: admission_reason, hospital_course, procedures,
 *    medications_on_discharge, follow_up_plan.
 * 4. Doctor reviews / edits inline (the panel turns into an editable form).
 * 5. "Sign & Discharge Patient" → `POST /api/doctor/ipd/{id}/discharge`
 *    flips the admission to DISCHARGED and creates an immutable
 *    DISCHARGE-type clinical note as audit trail.
 *
 * The HITL gate (`AIOutputReview`) ensures nothing is persisted until the
 * doctor explicitly accepts. Rejecting clears the draft and returns to the
 * "Generate" affordance.
 */

"use client";

import { useCallback, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle, CheckCircle2, FileSignature, Loader2, Sparkles,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { streamSSE } from "@/lib/utils/sse";
import {
  doctorAiApi, ipdApi,
  type AIDischargeEvent, type DischargeSummary, type IPDAdmissionDetail,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { AIOutputReview } from "@/components/doctor/notes/AIOutputReview";

interface DischargePanelProps {
  admission: IPDAdmissionDetail;
}

const SECTIONS: (keyof DischargeSummary)[] = [
  "admission_reason",
  "hospital_course",
  "procedures",
  "medications_on_discharge",
  "follow_up_plan",
];

const EMPTY_SUMMARY: DischargeSummary = {
  admission_reason: "",
  hospital_course: "",
  procedures: "",
  medications_on_discharge: "",
  follow_up_plan: "",
};

export function DischargePanel({ admission }: DischargePanelProps) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const [streamedText, setStreamedText] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [aiDraft, setAiDraft] = useState<DischargeSummary | null>(null);
  const [editable, setEditable] = useState<DischargeSummary>(EMPTY_SUMMARY);
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const isDischarged = admission.status === "DISCHARGED";

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setStreaming(false);
    setStreamedText("");
    setAiDraft(null);
    setEditable(EMPTY_SUMMARY);
    setAccepted(false);
    setError("");
  }, []);

  const generate = useCallback(() => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setStreamedText("");
    setAiDraft(null);
    setAccepted(false);
    setError("");
    setStreaming(true);

    streamSSE<AIDischargeEvent>(
      doctorAiApi.dischargeUrl,
      { admission_id: admission.id },
      (ev) => {
        if (ev.type === "token") {
          setStreamedText((prev) => prev + ev.content);
        } else if (ev.type === "discharge") {
          setAiDraft({
            admission_reason: ev.admission_reason,
            hospital_course: ev.hospital_course,
            procedures: ev.procedures,
            medications_on_discharge: ev.medications_on_discharge,
            follow_up_plan: ev.follow_up_plan,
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
        setError("Could not generate the discharge summary.");
      }
      setStreaming(false);
    });
  }, [admission.id]);

  const dischargeMutation = useMutation({
    mutationFn: () => ipdApi.signDischarge(admission.id, editable),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["doctor", "ipd"] });
      qc.invalidateQueries({ queryKey: ["doctor", "ipd", admission.id] });
    },
    onError: () => setError("Could not sign discharge. Please try again."),
  });

  if (isDischarged) {
    return (
      <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900 inline-flex items-center gap-2">
        <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden />
        {t.doctor.ai.discharge.signed}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-semibold inline-flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-primary" aria-hidden />
          {t.doctor.ai.discharge.title}
        </h3>
        {!streaming && !aiDraft && !accepted && (
          <Button onClick={generate} className="bg-primary hover:bg-primary/90" size="sm">
            <Sparkles className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            {t.doctor.ai.discharge.generate}
          </Button>
        )}
      </div>

      {error && (
        <p className="text-sm text-destructive flex items-center gap-1.5" role="alert">
          <AlertCircle className="h-3.5 w-3.5" aria-hidden />
          {error}
        </p>
      )}

      {/* AI streaming + review */}
      {(streaming || (aiDraft && !accepted)) && (
        <AIOutputReview
          isStreaming={streaming}
          canAccept={!!aiDraft}
          onAccept={() => {
            if (aiDraft) {
              setEditable(aiDraft);
              setAccepted(true);
              setAiDraft(null);
              setStreamedText("");
            }
          }}
          onReject={() => reset()}
          label={t.doctor.ai.discharge.title}
        >
          {aiDraft ? (
            <div className="grid gap-3">
              {SECTIONS.map((key) => (
                <div key={key} className="space-y-1">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                    {t.doctor.ai.discharge.sections[key]}
                  </p>
                  <p className="text-xs leading-relaxed whitespace-pre-wrap">
                    {aiDraft[key]}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <pre className="text-xs leading-relaxed whitespace-pre-wrap font-sans text-foreground/90">
              {streamedText}
              {streaming && (
                <span className="typing-cursor inline-block align-baseline ml-0.5" aria-hidden />
              )}
            </pre>
          )}
        </AIOutputReview>
      )}

      {/* Editable form once accepted */}
      {accepted && (
        <div className="space-y-3 rounded-xl border bg-background p-4">
          {SECTIONS.map((key) => (
            <div key={key} className="space-y-1.5">
              <label className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                {t.doctor.ai.discharge.sections[key]}
              </label>
              <Textarea
                value={editable[key]}
                onChange={(e) =>
                  setEditable((prev) => ({ ...prev, [key]: e.target.value }))
                }
                rows={3}
                className="resize-y text-sm"
                disabled={dischargeMutation.isPending}
              />
            </div>
          ))}

          <div className="flex flex-wrap justify-end gap-2 pt-2 border-t">
            <Button
              variant="ghost"
              onClick={reset}
              disabled={dischargeMutation.isPending}
            >
              {t.doctor.notes.cancel}
            </Button>
            <Button
              onClick={() => dischargeMutation.mutate()}
              disabled={dischargeMutation.isPending}
              className="bg-emerald-600 hover:bg-emerald-700"
            >
              {dischargeMutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              ) : (
                <FileSignature className="h-4 w-4 mr-2" aria-hidden />
              )}
              {dischargeMutation.isPending
                ? t.doctor.ai.discharge.signing
                : t.doctor.ai.discharge.sign}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
