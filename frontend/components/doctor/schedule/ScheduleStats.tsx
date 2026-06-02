"use client";

import { CheckCircle2, Lock, Stethoscope, Users, CalendarRange } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { ScheduleDay } from "@/lib/api";

interface ScheduleStatsProps {
  /** The selected day — KPIs summarise just this day (M19.9 schedule fix). */
  day: ScheduleDay | null;
  /** Active calendar mode — OPD shows token figures, Tele shows slot figures. */
  mode: "opd" | "tele";
}

export function ScheduleStats({ day, mode }: ScheduleStatsProps) {
  const { t } = useI18n();
  const s = t.doctor.schedule;

  // Per-day, mode-contextual figures (3 cards each, parallel OPD ↔ Tele).
  const items =
    mode === "opd"
      ? [
          {
            key: "opd_total", value: day?.opd_capacity ?? 0, icon: Stethoscope,
            label: s.statOpdCapacity, bg: "bg-blue-500/10", text: "text-blue-600",
          },
          {
            key: "opd_booked", value: day?.opd_booked ?? 0, icon: Users,
            label: s.statOpdBooked, bg: "bg-purple-500/10", text: "text-purple-600",
          },
          {
            key: "opd_avail", value: Math.max(0, (day?.opd_capacity ?? 0) - (day?.opd_booked ?? 0)),
            icon: CheckCircle2,
            label: s.statOpdAvailable, bg: "bg-emerald-500/10", text: "text-emerald-600",
          },
        ]
      : [
          {
            key: "tele_total",
            value: (day?.tele_available ?? 0) + (day?.tele_booked ?? 0) + (day?.tele_blocked ?? 0),
            icon: CalendarRange,
            label: s.statTeleTotal, bg: "bg-primary/10", text: "text-primary",
          },
          {
            key: "tele_avail", value: day?.tele_available ?? 0, icon: CheckCircle2,
            label: s.statTeleAvailable, bg: "bg-emerald-500/10", text: "text-emerald-600",
          },
          {
            key: "tele_blocked", value: day?.tele_blocked ?? 0, icon: Lock,
            label: s.statTeleBlocked, bg: "bg-rose-500/10", text: "text-rose-600",
          },
        ];

  return (
    <div className="grid gap-3 grid-cols-3">
      {items.map(({ key, value, icon: Icon, label, bg, text }) => (
        <Card key={key} className="hover:shadow-sm transition-shadow">
          <CardContent className="p-4">
            <div className="flex items-center justify-between mb-2">
              <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
                {label}
              </p>
              <span className={cn("h-8 w-8 rounded-lg flex items-center justify-center", bg)}>
                <Icon className={cn("h-4 w-4", text)} aria-hidden />
              </span>
            </div>
            <p className="text-2xl font-bold tabular-nums">{value}</p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
