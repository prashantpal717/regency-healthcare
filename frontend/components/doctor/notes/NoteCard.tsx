"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown, ChevronUp, FileSignature, GitBranch, Loader2,
  Pencil, Sparkles, UserCheck, Stethoscope,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { doctorApi, type ClinicalNote } from "@/lib/api";
import { formatDateTime } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

interface NoteCardProps {
  note: ClinicalNote;
  onAmend: (note: ClinicalNote) => void;
}

export function NoteCard({ note, onAmend }: NoteCardProps) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState(true);

  const countersignMutation = useMutation({
    mutationFn: () => doctorApi.countersignNote(note.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["doctor", "notes", note.patient_id] }),
  });

  const isAmendment = note.parent_note_id !== null;
  const isPending = note.status === "PENDING_COUNTERSIGNATURE";
  const isFinalized = note.status === "FINALIZED";

  const statusBadge =
    isPending     ? { label: t.doctor.notes.pendingBadge,    variant: "warning" as const }   :
    isFinalized   ? { label: t.doctor.notes.finalizedBadge,  variant: "success" as const }   :
                    { label: t.doctor.notes.draftBadge,      variant: "secondary" as const };

  return (
    <Card
      className={cn(
        "transition-shadow hover:shadow-sm",
        isPending && "ring-1 ring-amber-300 bg-amber-50/40"
      )}
    >
      <CardContent className="p-4 sm:p-5 space-y-3">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <Badge variant={statusBadge.variant} className="text-[10px]">
              {statusBadge.label}
            </Badge>
            <Badge variant="outline" className="text-[10px] tabular-nums">
              {t.doctor.notes.versionLabel.replace("{version}", String(note.version))}
            </Badge>
            {isAmendment && (
              <Badge variant="outline" className="text-[10px] gap-1 text-amber-700 border-amber-300">
                <GitBranch className="h-3 w-3" aria-hidden />
                {t.doctor.notes.amended}
              </Badge>
            )}
            {note.ai_generated && (
              <Badge variant="outline" className="text-[10px] gap-1 text-primary border-primary/30">
                <Sparkles className="h-3 w-3" aria-hidden />
                {t.doctor.notes.aiBadge}
              </Badge>
            )}
          </div>
          <button
            onClick={() => setExpanded((v) => !v)}
            className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-0.5"
            aria-expanded={expanded}
          >
            {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        </div>

        {/* Author + dates */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <Stethoscope className="h-3 w-3" aria-hidden />
            {note.doctor_name}
          </span>
          {note.signed_at && (
            <span className="tabular-nums">
              <FileSignature className="inline h-3 w-3 mr-1" aria-hidden />
              {formatDateTime(note.signed_at)}
            </span>
          )}
          {note.countersigned_by_name && note.countersigned_at && (
            <span className="inline-flex items-center gap-1 tabular-nums">
              <UserCheck className="h-3 w-3" aria-hidden />
              {t.doctor.notes.countersignedBy.replace("{name}", note.countersigned_by_name)}
            </span>
          )}
        </div>

        {/* Body */}
        {expanded && (
          <div className="grid gap-3 sm:grid-cols-2 pt-1">
            {(["subjective", "objective", "assessment", "plan"] as const).map((field) => (
              <div key={field} className="space-y-1">
                <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                  {t.doctor.notes.sections[field]}
                </p>
                <p className="text-sm leading-relaxed whitespace-pre-wrap">
                  {note[field] || <span className="text-muted-foreground italic">—</span>}
                </p>
              </div>
            ))}
          </div>
        )}

        {/* Amendment reason */}
        {isAmendment && note.amendment_reason && (
          <div className="rounded-md bg-amber-100/60 border border-amber-200 px-3 py-2 text-xs text-amber-800">
            <span className="font-semibold">Reason: </span>{note.amendment_reason}
          </div>
        )}

        {/* Actions */}
        <div className="flex flex-wrap gap-2 justify-end pt-2 border-t">
          {isPending && (
            <Button
              size="sm"
              onClick={() => countersignMutation.mutate()}
              disabled={countersignMutation.isPending}
              className="bg-amber-600 hover:bg-amber-700"
            >
              {countersignMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />
              ) : (
                <UserCheck className="h-3.5 w-3.5 mr-1.5" aria-hidden />
              )}
              {t.doctor.notes.countersign}
            </Button>
          )}
          {isFinalized && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => onAmend(note)}
            >
              <Pencil className="h-3.5 w-3.5 mr-1.5" aria-hidden />
              {t.doctor.notes.amendButton}
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
