"use client";

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Lock, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { scheduleApi } from "@/lib/api";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface BlockTimeModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaultDate?: string;
}

export function BlockTimeModal({ open, onOpenChange, defaultDate }: BlockTimeModalProps) {
  const { t } = useI18n();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [date, setDate]     = useState(defaultDate ?? "");
  const [start, setStart]   = useState("09:00");
  const [end, setEnd]       = useState("12:00");
  const [reason, setReason] = useState("");
  const [error, setError]   = useState("");

  // Sync default date when prop changes (modal might be reopened on new day).
  useEffect(() => {
    if (open && defaultDate) setDate(defaultDate);
  }, [open, defaultDate]);

  const mutation = useMutation({
    mutationFn: () => scheduleApi.blockRange({
      date, start_time: start, end_time: end, reason: reason.trim(),
    }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["doctor", "schedule"] });
      const n = res.blocked_slot_ids.length;
      if (n === 0) {
        setError(t.doctor.schedule.blockModal.noSlotsInRange);
        return;
      }
      toast({
        title: t.doctor.schedule.blockModal.success.replace("{n}", String(n)),
      });
      reset();
      onOpenChange(false);
    },
    onError: () => setError(t.errors.generic),
  });

  function reset() {
    setStart("09:00"); setEnd("12:00"); setReason(""); setError("");
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!date || !start || !end) {
      setError(t.errors.generic);
      return;
    }
    if (end <= start) {
      setError(t.doctor.schedule.blockModal.invalidRange);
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
              <Lock className="h-4 w-4 text-rose-600" aria-hidden />
            </span>
            {t.doctor.schedule.blockModal.title}
          </DialogTitle>
          <DialogDescription>
            {t.doctor.schedule.blockModal.description}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4 pt-2">
          <div className="space-y-2">
            <label htmlFor="block-date" className="text-sm font-medium">
              {t.doctor.schedule.blockModal.dateLabel}
            </label>
            <Input
              id="block-date"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              required
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <label htmlFor="block-start" className="text-sm font-medium">
                {t.doctor.schedule.blockModal.startLabel}
              </label>
              <Input
                id="block-start"
                type="time"
                step="1800"
                value={start}
                onChange={(e) => setStart(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <label htmlFor="block-end" className="text-sm font-medium">
                {t.doctor.schedule.blockModal.endLabel}
              </label>
              <Input
                id="block-end"
                type="time"
                step="1800"
                value={end}
                onChange={(e) => setEnd(e.target.value)}
                required
              />
            </div>
          </div>

          <div className="space-y-2">
            <label htmlFor="block-reason" className="text-sm font-medium">
              {t.doctor.schedule.blockModal.reasonLabel}
            </label>
            <Input
              id="block-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={t.doctor.schedule.blockModal.reasonPlaceholder}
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
              {t.doctor.schedule.blockModal.cancel}
            </Button>
            <Button
              type="submit"
              disabled={mutation.isPending}
              className="bg-rose-600 hover:bg-rose-700"
            >
              {mutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              ) : (
                <Lock className="h-4 w-4 mr-2" aria-hidden />
              )}
              {t.doctor.schedule.blockModal.confirm}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
