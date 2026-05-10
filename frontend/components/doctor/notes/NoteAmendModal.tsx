"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, AlertCircle, Pencil } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorApi, type ClinicalNote } from "@/lib/api";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

interface NoteAmendModalProps {
  note: ClinicalNote | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function NoteAmendModal({ note, open, onOpenChange }: NoteAmendModalProps) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const [reason, setReason] = useState("");
  const [subjective, setSubjective] = useState("");
  const [objective,  setObjective ] = useState("");
  const [assessment, setAssessment] = useState("");
  const [plan,       setPlan      ] = useState("");
  const [error, setError] = useState("");

  // Pre-populate when the modal opens for a specific note
  function prefill() {
    if (!note) return;
    setSubjective(note.subjective);
    setObjective(note.objective);
    setAssessment(note.assessment);
    setPlan(note.plan);
    setReason("");
    setError("");
  }

  function reset() {
    setReason(""); setSubjective(""); setObjective("");
    setAssessment(""); setPlan(""); setError("");
  }

  const mutation = useMutation({
    mutationFn: () =>
      doctorApi.amendNote(note!.id, { reason, subjective, objective, assessment, plan }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["doctor", "notes", note?.patient_id] });
      reset();
      onOpenChange(false);
    },
    onError: () => setError("Could not save the amendment. Please try again."),
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!reason.trim()) {
      setError("Reason is required.");
      return;
    }
    setError("");
    mutation.mutate();
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (o && note) prefill();
        if (!o) reset();
        onOpenChange(o);
      }}
    >
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <span className="h-7 w-7 rounded-lg bg-amber-100 flex items-center justify-center">
              <Pencil className="h-4 w-4 text-amber-700" aria-hidden />
            </span>
            {t.doctor.notes.amendModal.title}
          </DialogTitle>
          <DialogDescription>
            {t.doctor.notes.amendModal.description}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4 pt-2">
          <div className="space-y-2">
            <label htmlFor="amend-reason" className="text-sm font-medium">
              {t.doctor.notes.amendModal.reasonLabel}
            </label>
            <Textarea
              id="amend-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={t.doctor.notes.amendModal.reasonPlaceholder}
              required
              rows={2}
              className="resize-none"
              autoFocus
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {([
              { key: "subjective", value: subjective, set: setSubjective },
              { key: "objective",  value: objective,  set: setObjective  },
              { key: "assessment", value: assessment, set: setAssessment },
              { key: "plan",       value: plan,       set: setPlan       },
            ] as const).map(({ key, value, set }) => (
              <div key={key} className="space-y-1.5">
                <label
                  htmlFor={`amend-${key}`}
                  className="text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                >
                  {t.doctor.notes.sections[key]}
                </label>
                <Textarea
                  id={`amend-${key}`}
                  value={value}
                  onChange={(e) => set(e.target.value)}
                  rows={3}
                  className="resize-y text-sm"
                />
              </div>
            ))}
          </div>

          {error && (
            <p className="text-sm text-destructive flex items-center gap-1.5" role="alert">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden />
              {error}
            </p>
          )}

          <DialogFooter className="gap-2 sm:gap-0">
            <Button
              type="button"
              variant="ghost"
              onClick={() => onOpenChange(false)}
              disabled={mutation.isPending}
            >
              {t.doctor.notes.amendModal.cancel}
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              )}
              {t.doctor.notes.amendModal.confirm}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
