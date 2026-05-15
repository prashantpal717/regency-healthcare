/**
 * Notes tab — clinical-notes panel inside the patient canvas.
 *
 * Lists existing notes for the patient (newest first) and hosts the
 * `SOAPEditor` inline when the doctor clicks "+ New SOAP Note". The
 * `NoteAmendModal` is mounted at the bottom so any signed note can spawn
 * an amendment dialog without losing scroll position.
 *
 * Per-note rendering is delegated to `NoteCard`, which owns its own
 * countersign / amend mutations. This component is just orchestration:
 * the editor open/close state and the currently-amending note pointer.
 */

"use client";

import { useState, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus, FileText } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorApi, type ClinicalNote } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { SOAPEditor, type SOAPEditorHandle } from "./SOAPEditor";
import { NoteCard } from "./NoteCard";
import { NoteAmendModal } from "./NoteAmendModal";

interface NotesTabProps {
  patientId: string;
}

export function NotesTab({ patientId }: NotesTabProps) {
  const { t } = useI18n();
  const [editorOpen, setEditorOpen] = useState(false);
  const [amendingNote, setAmendingNote] = useState<ClinicalNote | null>(null);
  const editorRef = useRef<SOAPEditorHandle>(null);

  const { data: notes, isLoading } = useQuery({
    queryKey: ["doctor", "notes", patientId],
    queryFn: () => doctorApi.listNotes(patientId),
    refetchInterval: 60_000,
  });

  return (
    <div className="space-y-4">
      {/* Toolbar */}
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{t.doctor.notes.title}</h2>
        {!editorOpen && (
          <Button
            onClick={() => {
              editorRef.current?.reset();
              setEditorOpen(true);
            }}
            className="bg-emerald-600 hover:bg-emerald-700"
          >
            <Plus className="h-4 w-4 mr-1.5" aria-hidden />
            {t.doctor.notes.newNote}
          </Button>
        )}
      </div>

      {editorOpen && (
        <SOAPEditor
          ref={editorRef}
          patientId={patientId}
          onCancel={() => setEditorOpen(false)}
          onSigned={() => setEditorOpen(false)}
        />
      )}

      {/* List */}
      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 2 }).map((_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : !notes || notes.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-muted-foreground">
          <FileText className="h-10 w-10 opacity-30" aria-hidden />
          <p className="text-sm">{t.doctor.notes.empty}</p>
        </div>
      ) : (
        <div className="space-y-3" role="list">
          {notes.map((n) => (
            <div key={n.id} role="listitem">
              <NoteCard note={n} onAmend={(note) => setAmendingNote(note)} />
            </div>
          ))}
        </div>
      )}

      <NoteAmendModal
        note={amendingNote}
        open={amendingNote !== null}
        onOpenChange={(o) => { if (!o) setAmendingNote(null); }}
      />
    </div>
  );
}
