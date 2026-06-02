/**
 * Day schedule — mode-separated viewer/editor (M19.9 fix).
 *
 * Renders the selected day's schedule in two sections that mirror the
 * "My Availability" editor so the doctor sees exactly what they configured:
 *
 *   1. **In-person (OPD)** — one card per OPD window: time range, a
 *      "tokens issued / capacity" figure, and a status badge
 *      (Planned / Scheduled / Live / Closed). Read-only (token issuance is
 *      driven by bookings + the Live OPD Queue, not by clicking here).
 *
 *   2. **Teleconsult** — each declared teleconsult window with its
 *      individual slots as a clickable grid:
 *        - AVAILABLE — green; click to BLOCK.
 *        - BOOKED    — blue, read-only; patient name + complaint + canvas link.
 *        - BLOCKED   — rose; click to free up.
 *      A window with no generated slots still shows (so the doctor sees the
 *      declared availability) with a short "opens for booking once
 *      published" hint.
 *
 * Block/unblock fires `PATCH /api/doctor/schedule/slots/{id}`; booked slots
 * can't be edited inline (toast directs to cancel the appointment first).
 */

"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import {
  CheckCircle2, ClipboardCheck, Loader2, Lock, Siren, User, Stethoscope, Video,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import {
  scheduleApi,
  type ScheduleDay, type ScheduleSlot, type ScheduleOpdWindow, type ScheduleTeleWindow,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

interface SlotGridProps {
  day: ScheduleDay;
  /** Which mode's windows to render (M19.9 schedule fix — split calendars). */
  mode: "opd" | "tele";
}

function tmpl(s: string, vars: Record<string, string | number>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

// ── OPD window card (read-only) ────────────────────────────────────────────
function OpdWindowCard({ win }: { win: ScheduleOpdWindow }) {
  const { t } = useI18n();
  const wv = t.doctor.schedule.weekView;
  const tone =
    win.status === "ACTIVE"
      ? "border-emerald-300 bg-emerald-50"
      : win.status === "CLOSED"
      ? "border-muted bg-muted/30"
      : "border-blue-200 bg-blue-50/60";
  const badgeVariant =
    win.status === "ACTIVE" ? "default" : win.status === "CLOSED" ? "secondary" : "outline";

  return (
    <div className={cn("rounded-lg border px-3 py-2.5", tone)}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-semibold tabular-nums text-sm">
            {win.start_time}–{win.end_time}
          </p>
          <p className="text-xs text-muted-foreground mt-0.5">
            {tmpl(wv.tokensOfCap, { issued: win.tokens_issued, cap: win.max_capacity })}
            {win.tokens_completed > 0 && (
              <> · {tmpl(wv.completedCount, { n: win.tokens_completed })}</>
            )}
          </p>
        </div>
        <Badge variant={badgeVariant} className="text-[10px] shrink-0">
          {wv.statusBadge[win.status]}
        </Badge>
      </div>
      {/* capacity bar */}
      <div className="mt-2 h-1.5 w-full rounded-full bg-black/5 overflow-hidden">
        <div
          className="h-full bg-blue-500/70"
          style={{ width: `${win.max_capacity ? Math.min(100, (win.tokens_issued / win.max_capacity) * 100) : 0}%` }}
          aria-hidden
        />
      </div>
    </div>
  );
}

// ── Teleconsult slot cell (block/unblock) ──────────────────────────────────
function SlotCell({ slot, pending, onToggle }: {
  slot: ScheduleSlot; pending: boolean; onToggle: (s: ScheduleSlot) => void;
}) {
  const { t } = useI18n();
  const isAvailable = slot.status === "AVAILABLE";
  const isBooked = slot.status === "BOOKED";
  const isBlocked = slot.status === "BLOCKED";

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
                {slot.is_emergency && <Siren className="h-3 w-3 text-rose-600" aria-hidden />}
                <User className="h-3 w-3" aria-hidden />
                {slot.patient_name}
              </p>
              {slot.chief_complaint && (
                <p className="text-[11px] text-blue-700/80 line-clamp-1">{slot.chief_complaint}</p>
              )}
            </div>
          )}
          {isBlocked && slot.block_reason && (
            <p className="text-[11px] mt-1 italic">{slot.block_reason}</p>
          )}
          {isAvailable && (
            <p className="text-[11px] mt-1 opacity-70">{t.doctor.schedule.legendAvailable}</p>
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

function TeleWindowBlock({ win, pendingId, onToggle }: {
  win: ScheduleTeleWindow;
  pendingId: string | null;
  onToggle: (s: ScheduleSlot) => void;
}) {
  const { t } = useI18n();
  const wv = t.doctor.schedule.weekView;
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <span className="font-semibold tabular-nums">{win.start_time}–{win.end_time}</span>
        {win.slot_minutes != null && <span>· {tmpl(wv.slotMins, { n: win.slot_minutes })}</span>}
      </div>
      {win.slots.length === 0 ? (
        <p className="text-[11px] text-muted-foreground italic py-2">{wv.notGenerated}</p>
      ) : (
        <div className="grid gap-2 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
          {win.slots.map((s) => (
            <SlotCell key={s.id} slot={s} pending={pendingId === s.id} onToggle={onToggle} />
          ))}
        </div>
      )}
    </div>
  );
}

export function SlotGrid({ day, mode }: SlotGridProps) {
  const { t } = useI18n();
  const wv = t.doctor.schedule.weekView;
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
    mutation.mutate({ id: slot.id, next: slot.status === "AVAILABLE" ? "BLOCKED" : "AVAILABLE" });
  }

  // M19.9 schedule fix — render only the active calendar mode's section.
  if (mode === "opd") {
    return (
      <section>
        <h3 className="flex items-center gap-2 text-sm font-semibold mb-3">
          <Stethoscope className="h-4 w-4 text-blue-600" aria-hidden />
          {wv.opdSection}
        </h3>
        {day.opd_windows.length > 0 ? (
          <div className="grid gap-2 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
            {day.opd_windows.map((w, i) => <OpdWindowCard key={`${w.session_id ?? "p"}-${i}`} win={w} />)}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground py-6 text-center">{wv.opdEmpty}</p>
        )}
      </section>
    );
  }

  return (
    <section>
      <h3 className="flex items-center gap-2 text-sm font-semibold mb-3">
        <Video className="h-4 w-4 text-purple-600" aria-hidden />
        {wv.teleSection}
      </h3>
      {day.teleconsult_windows.length > 0 ? (
        <div className="space-y-4">
          {day.teleconsult_windows.map((w, i) => (
            <TeleWindowBlock key={`tw-${i}`} win={w} pendingId={pendingId} onToggle={handleToggle} />
          ))}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground py-6 text-center">{wv.teleEmpty}</p>
      )}
    </section>
  );
}
