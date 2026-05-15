/**
 * Slot grid — Phase 5 daily schedule viewer / editor.
 *
 * Renders all slots for the selected day as a responsive grid of cells.
 * Each cell shows its time window plus state-specific content:
 *
 *   - **AVAILABLE** — green; click to flip to BLOCKED.
 *   - **BOOKED**    — blue, read-only; shows patient name + chief complaint
 *                      + emergency indicator if applicable; links to the
 *                      patient canvas via the bottom "Open patient →" pill.
 *   - **BLOCKED**   — rose; shows the block reason in italics; click to
 *                      free up.
 *
 * Mutations
 * ---------
 * Toggling fires `PATCH /api/doctor/schedule/slots/{id}` with the next
 * state. While in flight the cell shows a spinner and disables clicks.
 * Booked slots cannot be edited inline — attempting to do so triggers a
 * destructive toast directing the doctor to cancel the appointment first.
 *
 * Companion components
 * --------------------
 * `WeekStrip` picks the day, `ScheduleStats` shows totals,
 * `BookedListPanel` is the right-side companion that lists only the
 * booked slots for the same day, and `BlockTimeModal` covers
 * range-blocking.
 */

"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import {
  CheckCircle2, ClipboardCheck, Loader2, Lock, Siren, User,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { scheduleApi, type ScheduleDay, type ScheduleSlot } from "@/lib/api";
import { cn } from "@/lib/utils";

interface SlotGridProps {
  day: ScheduleDay;
}

interface SlotCellProps {
  slot: ScheduleSlot;
  pending: boolean;
  onToggle: (slot: ScheduleSlot) => void;
}

function SlotCell({ slot, pending, onToggle }: SlotCellProps) {
  const { t } = useI18n();
  const isAvailable = slot.status === "AVAILABLE";
  const isBooked    = slot.status === "BOOKED";
  const isBlocked   = slot.status === "BLOCKED";

  const Icon = isAvailable ? CheckCircle2 : isBooked ? ClipboardCheck : Lock;
  const tone = isAvailable
    ? "bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-800"
    : isBooked
    ? "bg-blue-50 border-blue-200 text-blue-900"
    : "bg-rose-50 hover:bg-rose-100 border-rose-200 text-rose-800";

  const time = `${slot.start_time}–${slot.end_time}`;

  return (
    <button
      type="button"
      disabled={isBooked || pending}
      onClick={() => !isBooked && onToggle(slot)}
      className={cn(
        "w-full text-left rounded-lg border px-3 py-2.5 transition-all relative",
        tone,
        !isBooked && !pending && "cursor-pointer hover:shadow-sm",
        isBooked && "cursor-default ring-1 ring-blue-300",
        pending && "opacity-60 cursor-wait"
      )}
      aria-label={`${time} — ${slot.status}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="font-semibold tabular-nums text-sm">{time}</p>

          {isBooked && slot.patient_name && (
            <div className="mt-1 space-y-0.5">
              <p className="text-xs font-medium inline-flex items-center gap-1">
                {slot.is_emergency && (
                  <Siren className="h-3 w-3 text-rose-600" aria-hidden />
                )}
                <User className="h-3 w-3" aria-hidden />
                {slot.patient_name}
              </p>
              {slot.chief_complaint && (
                <p className="text-[11px] text-blue-700/80 line-clamp-1">
                  {slot.chief_complaint}
                </p>
              )}
            </div>
          )}

          {isBlocked && slot.block_reason && (
            <p className="text-[11px] mt-1 italic">
              {slot.block_reason}
            </p>
          )}

          {isAvailable && (
            <p className="text-[11px] mt-1 opacity-70">
              {t.doctor.schedule.legendAvailable}
            </p>
          )}
        </div>

        <span className="shrink-0 mt-0.5">
          {pending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin opacity-70" aria-hidden />
          ) : (
            <Icon className="h-3.5 w-3.5" aria-hidden />
          )}
        </span>
      </div>

      {isBooked && slot.patient_id && (
        <Link
          href={`/doctor/patients/${slot.patient_id}`}
          className="absolute inset-x-0 bottom-0 px-3 py-1.5 text-[10px] font-medium text-blue-700 hover:underline rounded-b-lg bg-blue-100/40"
          onClick={(e) => e.stopPropagation()}
        >
          {t.doctor.schedule.openPatient} →
        </Link>
      )}
    </button>
  );
}

export function SlotGrid({ day }: SlotGridProps) {
  const { t } = useI18n();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [pendingId, setPendingId] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: ({ id, next }: { id: string; next: "AVAILABLE" | "BLOCKED" }) =>
      scheduleApi.setSlot(id, {
        status: next,
        block_reason: next === "BLOCKED" ? "Blocked by doctor" : undefined,
      }),
    onMutate: ({ id }) => setPendingId(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["doctor", "schedule"] }),
    onError: () => toast({ title: t.errors.generic, variant: "destructive" }),
    onSettled: () => setPendingId(null),
  });

  function handleToggle(slot: ScheduleSlot) {
    if (slot.status === "BOOKED") {
      toast({ title: t.doctor.schedule.cannotEditBooked, variant: "destructive" });
      return;
    }
    mutation.mutate({
      id: slot.id,
      next: slot.status === "AVAILABLE" ? "BLOCKED" : "AVAILABLE",
    });
  }

  if (day.slots.length === 0) {
    return (
      <p className="text-sm text-muted-foreground py-8 text-center">
        {t.doctor.schedule.noSlots}
      </p>
    );
  }

  return (
    <div className="grid gap-2 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
      {day.slots.map((s) => (
        <SlotCell
          key={s.id}
          slot={s}
          pending={pendingId === s.id}
          onToggle={handleToggle}
        />
      ))}
    </div>
  );
}
