"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Siren, AlertCircle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorApi } from "@/lib/api";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

interface EmergencyInsertModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function EmergencyInsertModal({ open, onOpenChange }: EmergencyInsertModalProps) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const [name, setName] = useState("");
  const [complaint, setComplaint] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  function reset() {
    setName(""); setComplaint(""); setReason(""); setError("");
  }

  const mutation = useMutation({
    mutationFn: () =>
      doctorApi.insertEmergency({
        patient_name: name.trim(),
        chief_complaint: complaint.trim(),
        reason: reason.trim(),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["doctor", "queue"] });
      reset();
      onOpenChange(false);
    },
    onError: () => setError("Could not insert emergency patient. Please try again."),
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !complaint.trim() || !reason.trim()) {
      setError("All fields are required.");
      return;
    }
    setError("");
    mutation.mutate();
  }

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) reset(); onOpenChange(o); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <span className="h-7 w-7 rounded-lg bg-rose-100 flex items-center justify-center">
              <Siren className="h-4 w-4 text-rose-600" aria-hidden />
            </span>
            {t.doctor.queue.emergency.title}
          </DialogTitle>
          <DialogDescription>
            {t.doctor.queue.emergency.description}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4 pt-2">
          <div className="space-y-2">
            <label htmlFor="emg-name" className="text-sm font-medium">
              {t.doctor.queue.emergency.nameLabel}
            </label>
            <Input
              id="emg-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t.doctor.queue.emergency.namePlaceholder}
              required
              autoFocus
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="emg-complaint" className="text-sm font-medium">
              {t.doctor.queue.emergency.complaintLabel}
            </label>
            <Input
              id="emg-complaint"
              value={complaint}
              onChange={(e) => setComplaint(e.target.value)}
              placeholder={t.doctor.queue.emergency.complaintPlaceholder}
              required
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="emg-reason" className="text-sm font-medium">
              {t.doctor.queue.emergency.reasonLabel}
            </label>
            <Textarea
              id="emg-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={t.doctor.queue.emergency.reasonPlaceholder}
              required
              rows={3}
              className="resize-none"
            />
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
              {t.doctor.queue.emergency.cancel}
            </Button>
            <Button
              type="submit"
              disabled={mutation.isPending}
              className="bg-rose-600 hover:bg-rose-700"
            >
              {mutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              ) : (
                <Siren className="h-4 w-4 mr-2" aria-hidden />
              )}
              {t.doctor.queue.emergency.confirm}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
