/**
 * SOAP note editor — the authoring surface for Phase 2 clinical notes.
 *
 * Three input modes, switchable via top-of-card tabs:
 *
 *   - **Manual**  — type directly into the four SOAP textareas.
 *   - **Voice**   — `VoiceDictation` uses the Web Speech API to append
 *                   transcribed text into the active section.
 *   - **AI**      — `AISOAPStream` calls `/api/doctor/ai/soap-generate`,
 *                   streams a draft, and on Accept fills all four fields
 *                   in one go. The HITL gate is enforced by
 *                   `AIOutputReview` inside `AISOAPStream` — the doctor
 *                   must explicitly accept before any field is touched.
 *
 * Lifecycle
 * ---------
 * - "Save Draft" → `POST /api/doctor/notes` (or PATCH on the existing
 *   draft ID) — note stays editable.
 * - "Sign & Finalise" → ensures the draft is persisted, then
 *   `PATCH /notes/{id}/sign`. Finalised notes are immutable; further
 *   edits go through the amendment flow.
 *
 * The `aiAccepted` flag is propagated to the backend as `ai_generated=true`
 * so audit / search can identify AI-assisted notes.
 *
 * Exposes a `SOAPEditorHandle` ref API with a `reset()` method so parent
 * orchestrators (e.g. `NotesTab`) can clear the editor between sessions.
 */

"use client";

import { useState, forwardRef, useImperativeHandle } from "react";
import { Loader2, FileSignature, Save, X, Sparkles, Mic, Pencil } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { doctorApi, type ClinicalNote } from "@/lib/api";
import { cn } from "@/lib/utils";
import { VoiceDictation } from "./VoiceDictation";
import { AISOAPStream } from "./AISOAPStream";
import { TemplateSelector } from "./TemplateSelector";
import type { SoapField, SoapDraft } from "./types";
import { EMPTY_SOAP } from "./types";
import type { ClinicalTemplate } from "@/lib/api";

type InputMode = "manual" | "voice" | "ai";

export interface SOAPEditorHandle {
  reset: () => void;
}

interface SOAPEditorProps {
  patientId: string;
  initialDraft?: SoapDraft;
  onCancel: () => void;
  onSigned?: (note: ClinicalNote) => void;
}

export const SOAPEditor = forwardRef<SOAPEditorHandle, SOAPEditorProps>(function SOAPEditor(
  { patientId, initialDraft, onCancel, onSigned },
  ref
) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const [mode, setMode] = useState<InputMode>("manual");
  const [draft, setDraft] = useState<SoapDraft>(initialDraft ?? EMPTY_SOAP);
  const [draftId, setDraftId] = useState<string | null>(null);
  const [aiAccepted, setAiAccepted] = useState(false);
  const [error, setError] = useState("");

  useImperativeHandle(ref, () => ({
    reset: () => { setDraft(EMPTY_SOAP); setDraftId(null); setError(""); },
  }));

  function setField(field: SoapField, value: string) {
    setDraft((d) => ({ ...d, [field]: value }));
  }

  // Save-or-create draft
  const saveDraftMutation = useMutation({
    mutationFn: async (): Promise<ClinicalNote> => {
      if (draftId) {
        return doctorApi.updateDraft(draftId, draft);
      }
      const created = await doctorApi.createNote({
        patient_id: patientId,
        ai_generated: aiAccepted,
        ...draft,
      });
      setDraftId(created.id);
      return created;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["doctor", "notes", patientId] }),
    onError: () => setError("Could not save the draft. Please try again."),
  });

  // Sign (must save first if not yet a draft on the server)
  const signMutation = useMutation({
    mutationFn: async (): Promise<ClinicalNote> => {
      let id = draftId;
      if (!id) {
        const created = await doctorApi.createNote({
          patient_id: patientId,
          ai_generated: aiAccepted,
          ...draft,
        });
        id = created.id;
        setDraftId(id);
      } else {
        await doctorApi.updateDraft(id, draft);
      }
      return doctorApi.signNote(id);
    },
    onSuccess: (signed) => {
      qc.invalidateQueries({ queryKey: ["doctor", "notes", patientId] });
      onSigned?.(signed);
    },
    onError: () => setError("Could not sign the note. Please try again."),
  });

  const isBusy = saveDraftMutation.isPending || signMutation.isPending;
  const hasContent = !!(draft.subjective || draft.objective || draft.assessment || draft.plan);

  function appendToField(field: SoapField, text: string) {
    setDraft((d) => ({
      ...d,
      [field]: d[field] ? `${d[field]} ${text}` : text,
    }));
  }

  return (
    <Card className="ring-1 ring-emerald-500/20">
      <CardContent className="p-4 sm:p-5 space-y-4">
        {/* Header row */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b">
          <p className="text-sm font-semibold inline-flex items-center gap-2">
            <FileSignature className="h-4 w-4 text-emerald-700" aria-hidden />
            {t.doctor.notes.newNote}
          </p>
          <div className="flex items-center gap-2">
            <TemplateSelector
              disabled={isBusy}
              onApply={(tpl: ClinicalTemplate) => {
                setDraft({
                  subjective: tpl.subjective,
                  objective:  tpl.objective,
                  assessment: tpl.assessment,
                  plan:       tpl.plan,
                });
                setAiAccepted(false);
                setMode("manual");
              }}
            />
            <Button
              variant="ghost" size="icon"
              onClick={onCancel}
              disabled={isBusy}
              aria-label={t.doctor.notes.cancel}
              className="h-7 w-7"
            >
              <X className="h-4 w-4" aria-hidden />
            </Button>
          </div>
        </div>

        {/* Mode tabs */}
        <div className="inline-flex rounded-full border bg-muted/40 p-1 text-xs">
          {([
            { key: "manual", icon: Pencil,   label: t.doctor.notes.input.manual },
            { key: "voice",  icon: Mic,      label: t.doctor.notes.input.voice  },
            { key: "ai",     icon: Sparkles, label: t.doctor.notes.input.ai     },
          ] as const).map(({ key, icon: Icon, label }) => (
            <button
              key={key}
              onClick={() => setMode(key)}
              className={cn(
                "px-3 py-1 rounded-full font-medium inline-flex items-center gap-1.5 transition-all",
                mode === key
                  ? "bg-background text-emerald-700 shadow-sm border border-emerald-500/20"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden />
              {label}
            </button>
          ))}
        </div>

        {mode === "voice" && (
          <VoiceDictation onTranscript={appendToField} />
        )}
        {mode === "ai" && (
          <AISOAPStream
            patientId={patientId}
            onAccept={(soap) => {
              setDraft(soap);
              setAiAccepted(true);
              setMode("manual");
            }}
          />
        )}
        {aiAccepted && mode === "manual" && (
          <p className="text-[11px] text-primary inline-flex items-center gap-1.5 -mb-1">
            <Sparkles className="h-3 w-3" aria-hidden />
            {t.doctor.notes.aiBadge}
          </p>
        )}

        {/* SOAP fields */}
        <div className="grid gap-3 sm:grid-cols-2">
          {(["subjective", "objective", "assessment", "plan"] as SoapField[]).map((field) => (
            <div key={field} className="space-y-1.5">
              <label
                htmlFor={`soap-${field}`}
                className="text-xs font-semibold uppercase tracking-wider text-muted-foreground"
              >
                {t.doctor.notes.sections[field]}
              </label>
              <Textarea
                id={`soap-${field}`}
                value={draft[field]}
                onChange={(e) => setField(field, e.target.value)}
                placeholder={t.doctor.notes.placeholders[field]}
                rows={4}
                className="resize-y text-sm"
                disabled={isBusy}
              />
            </div>
          ))}
        </div>

        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}

        {/* Footer actions */}
        <div className="flex flex-wrap gap-2 justify-end pt-2 border-t">
          <Button variant="ghost" onClick={onCancel} disabled={isBusy}>
            {t.doctor.notes.cancel}
          </Button>
          <Button
            variant="outline"
            onClick={() => saveDraftMutation.mutate()}
            disabled={isBusy || !hasContent}
          >
            {saveDraftMutation.isPending ? (
              <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
            ) : (
              <Save className="h-4 w-4 mr-2" aria-hidden />
            )}
            {t.doctor.notes.saveDraft}
          </Button>
          <Button
            onClick={() => signMutation.mutate()}
            disabled={isBusy || !hasContent}
            className="bg-emerald-600 hover:bg-emerald-700"
          >
            {signMutation.isPending ? (
              <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
            ) : (
              <FileSignature className="h-4 w-4 mr-2" aria-hidden />
            )}
            {t.doctor.notes.sign}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
});
