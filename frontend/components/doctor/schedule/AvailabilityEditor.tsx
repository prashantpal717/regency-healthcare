"use client";

/**
 * AvailabilityEditor — doctor's weekly availability template (M19.9 P2A).
 *
 * Lets a doctor declare, per weekday, the time windows they work and
 * whether each is **OPD** (in-person token queue) or **Teleconsultation**
 * (fixed-length slots). This is the source of truth that drives:
 *   - the public doctor-profile "Available Days" + slot picker,
 *   - OPD session materialisation + token capacity (P2B),
 *   - the live queue (P2C/P2D).
 *
 * Mode-dependent inputs (mirrors the backend invariant in
 * docs/dual-mode-scheduling-design.md):
 *   - OPD          → a required "Patients to screen (max tokens)" number.
 *                    This is the doctor's binding capacity = bookable tokens.
 *   - Teleconsult  → a required "Slot length (minutes)" number.
 *
 * Server state via React Query; the cache key is doctor-scoped implicitly
 * (the endpoint is `/doctor/me/*`, resolved from the JWT). Mutations
 * invalidate `["doctor","availability"]` so the grid refreshes.
 */

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, Stethoscope, Video, Loader2, X } from "lucide-react";

import {
  availabilityApi,
  type AvailabilityRule,
  type AvailabilityMode,
} from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

interface DraftRule {
  weekday: number;
  mode: AvailabilityMode;
  start_time: string;
  end_time: string;
  max_capacity: string;          // string in form, parsed on submit
  slot_duration_minutes: string;
}

const EMPTY_DRAFT: DraftRule = {
  weekday: 0,
  mode: "OPD",
  start_time: "09:00",
  end_time: "11:00",
  max_capacity: "30",
  slot_duration_minutes: "15",
};

export function AvailabilityEditor() {
  const { t, isHindi } = useI18n();
  const a = t.doctor.schedule.availability;
  const qc = useQueryClient();
  const { toast } = useToast();

  const [showForm, setShowForm] = useState(false);
  const [draft, setDraft] = useState<DraftRule>(EMPTY_DRAFT);

  const { data, isLoading } = useQuery({
    queryKey: ["doctor", "availability"],
    queryFn: availabilityApi.list,
    staleTime: 30_000,
  });

  const addMutation = useMutation({
    mutationFn: () =>
      availabilityApi.addRule({
        weekday: draft.weekday,
        mode: draft.mode,
        start_time: draft.start_time,
        end_time: draft.end_time,
        // Send only the field the mode requires; the other stays null so
        // the backend's mode validation passes.
        max_capacity: draft.mode === "OPD" ? Number(draft.max_capacity) : null,
        slot_duration_minutes:
          draft.mode === "TELECONSULT" ? Number(draft.slot_duration_minutes) : null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["doctor", "availability"] });
      setShowForm(false);
      setDraft(EMPTY_DRAFT);
      toast({ title: a.saved, variant: "default" });
    },
    onError: (err: any) => {
      // Surface the backend's specific message (overlap, capacity, etc.).
      const msg = err?.message ?? a.overlapError;
      toast({ title: msg, variant: "destructive" });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => availabilityApi.deleteRule(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["doctor", "availability"] });
      toast({ title: a.removed, variant: "default" });
    },
    onError: (err: any) => {
      // 409 → patients have bookings on that weekday.
      const msg = err?.status === 409 ? a.deleteBlockedBookings : (err?.message ?? "Error");
      toast({ title: msg, variant: "destructive" });
    },
  });

  // Group rules by weekday for the grid.
  const byWeekday = useMemo(() => {
    const map: Record<number, AvailabilityRule[]> = {};
    for (const r of data?.rules ?? []) {
      (map[r.weekday] ??= []).push(r);
    }
    for (const k of Object.keys(map)) {
      map[Number(k)].sort((x, y) => x.start_time.localeCompare(y.start_time));
    }
    return map;
  }, [data]);

  function fmt(tpl: string, n: number): string {
    return tpl.replace("{n}", String(n));
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3 pb-3">
        <div>
          <CardTitle className={cn("text-base sm:text-lg", isHindi && "font-hindi")}>
            {a.title}
          </CardTitle>
          <p className={cn("text-xs sm:text-sm text-muted-foreground mt-1 max-w-xl", isHindi && "font-hindi")}>
            {a.subtitle}
          </p>
        </div>
        {!showForm && (
          <Button size="sm" onClick={() => setShowForm(true)} className="shrink-0">
            <Plus className="h-4 w-4 mr-1.5" aria-hidden />
            {a.addWindow}
          </Button>
        )}
      </CardHeader>

      <CardContent className="space-y-4">
        {/* Add-window form */}
        {showForm && (
          <div className="rounded-xl border border-primary/20 bg-primary/5 p-3 sm:p-4 space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-sm font-semibold">{a.addWindow}</p>
              <button
                onClick={() => { setShowForm(false); setDraft(EMPTY_DRAFT); }}
                className="text-muted-foreground hover:text-foreground"
                aria-label={a.cancel}
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {/* Weekday */}
              <label className="text-xs font-medium space-y-1">
                <span className="text-muted-foreground">{a.weekdayLabel}</span>
                <select
                  value={draft.weekday}
                  onChange={(e) => setDraft({ ...draft, weekday: Number(e.target.value) })}
                  className="w-full h-9 px-2 rounded-md border bg-background text-sm"
                >
                  {[0, 1, 2, 3, 4, 5, 6].map((w) => (
                    <option key={w} value={w}>
                      {a.weekdays[w as keyof typeof a.weekdays]}
                    </option>
                  ))}
                </select>
              </label>

              {/* Mode */}
              <label className="text-xs font-medium space-y-1">
                <span className="text-muted-foreground">{a.modeLabel}</span>
                <select
                  value={draft.mode}
                  onChange={(e) => setDraft({ ...draft, mode: e.target.value as AvailabilityMode })}
                  className="w-full h-9 px-2 rounded-md border bg-background text-sm"
                >
                  <option value="OPD">{a.opd}</option>
                  <option value="TELECONSULT">{a.teleconsult}</option>
                </select>
              </label>

              <div className="hidden sm:block" />

              {/* Times */}
              <label className="text-xs font-medium space-y-1">
                <span className="text-muted-foreground">{a.startLabel}</span>
                <Input
                  type="time"
                  value={draft.start_time}
                  onChange={(e) => setDraft({ ...draft, start_time: e.target.value })}
                  className="h-9"
                />
              </label>
              <label className="text-xs font-medium space-y-1">
                <span className="text-muted-foreground">{a.endLabel}</span>
                <Input
                  type="time"
                  value={draft.end_time}
                  onChange={(e) => setDraft({ ...draft, end_time: e.target.value })}
                  className="h-9"
                />
              </label>
            </div>

            {/* Mode-dependent capacity / slot-length input */}
            {draft.mode === "OPD" ? (
              <label className="text-xs font-medium space-y-1 block">
                <span className="text-muted-foreground">{a.capacityLabel}</span>
                <Input
                  type="number"
                  min={1}
                  max={500}
                  value={draft.max_capacity}
                  onChange={(e) => setDraft({ ...draft, max_capacity: e.target.value })}
                  className="h-9 max-w-[200px]"
                />
                <span className="text-[11px] text-muted-foreground block">{a.capacityHelp}</span>
              </label>
            ) : (
              <label className="text-xs font-medium space-y-1 block">
                <span className="text-muted-foreground">{a.slotLengthLabel}</span>
                <Input
                  type="number"
                  min={5}
                  max={120}
                  step={5}
                  value={draft.slot_duration_minutes}
                  onChange={(e) => setDraft({ ...draft, slot_duration_minutes: e.target.value })}
                  className="h-9 max-w-[200px]"
                />
                <span className="text-[11px] text-muted-foreground block">{a.slotLengthHelp}</span>
              </label>
            )}

            <div className="flex gap-2 pt-1">
              <Button
                size="sm"
                onClick={() => addMutation.mutate()}
                disabled={addMutation.isPending}
              >
                {addMutation.isPending && <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />}
                {a.save}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => { setShowForm(false); setDraft(EMPTY_DRAFT); }}
              >
                {a.cancel}
              </Button>
            </div>
          </div>
        )}

        {/* Weekly grid */}
        {isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
          </div>
        ) : (data?.rules.length ?? 0) === 0 ? (
          <p className="text-sm text-muted-foreground italic py-6 text-center">{a.noRules}</p>
        ) : (
          <div className="space-y-2">
            {[0, 1, 2, 3, 4, 5, 6].map((wd) => {
              const rules = byWeekday[wd];
              if (!rules || rules.length === 0) return null;
              return (
                <div key={wd} className="flex items-start gap-3 rounded-lg border p-2.5">
                  <div className="w-20 shrink-0 pt-1">
                    <span className="text-sm font-semibold">
                      {a.weekdaysShort[wd as keyof typeof a.weekdaysShort]}
                    </span>
                  </div>
                  <div className="flex-1 flex flex-wrap gap-2">
                    {rules.map((r) => (
                      <div
                        key={r.id}
                        className={cn(
                          "inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5",
                          r.mode === "OPD"
                            ? "border-blue-300/60 bg-blue-50/70"
                            : "border-violet-300/60 bg-violet-50/70",
                        )}
                      >
                        {r.mode === "OPD"
                          ? <Stethoscope className="h-3.5 w-3.5 text-blue-600 shrink-0" aria-hidden />
                          : <Video className="h-3.5 w-3.5 text-violet-600 shrink-0" aria-hidden />}
                        <span className="text-xs font-medium tabular-nums">
                          {r.start_time}–{r.end_time}
                        </span>
                        <Badge variant="secondary" className="text-[10px] px-1.5 py-0">
                          {r.mode === "OPD"
                            ? fmt(a.capacityBadge, r.max_capacity ?? 0)
                            : fmt(a.slotBadge, r.slot_duration_minutes ?? 0)}
                        </Badge>
                        <button
                          onClick={() => {
                            if (window.confirm(a.deleteConfirm)) deleteMutation.mutate(r.id);
                          }}
                          disabled={deleteMutation.isPending}
                          className="text-muted-foreground hover:text-rose-600 transition-colors"
                          aria-label={a.deleteConfirm}
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
