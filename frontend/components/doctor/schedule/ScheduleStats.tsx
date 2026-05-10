"use client";

import { CalendarRange, CheckCircle2, ClipboardCheck, Lock } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { DoctorSchedule } from "@/lib/api";

interface ScheduleStatsProps {
  totals: DoctorSchedule["totals"];
}

export function ScheduleStats({ totals }: ScheduleStatsProps) {
  const { t } = useI18n();
  const items = [
    {
      key: "total",     value: totals.total,     icon: CalendarRange,
      label: t.doctor.schedule.slotsTotal,
      bg: "bg-primary/10",      text: "text-primary",
    },
    {
      key: "available", value: totals.available, icon: CheckCircle2,
      label: t.doctor.schedule.slotsAvailable,
      bg: "bg-emerald-500/10",  text: "text-emerald-600",
    },
    {
      key: "booked",    value: totals.booked,    icon: ClipboardCheck,
      label: t.doctor.schedule.slotsBooked,
      bg: "bg-blue-500/10",     text: "text-blue-600",
    },
    {
      key: "blocked",   value: totals.blocked,   icon: Lock,
      label: t.doctor.schedule.slotsBlocked,
      bg: "bg-rose-500/10",     text: "text-rose-600",
    },
  ] as const;

  return (
    <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
      {items.map(({ key, value, icon: Icon, label, bg, text }) => (
        <Card key={key} className="hover:shadow-sm transition-shadow">
          <CardContent className="p-4">
            <div className="flex items-center justify-between mb-2">
              <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
                {label}
              </p>
              <span
                className={cn("h-8 w-8 rounded-lg flex items-center justify-center", bg)}
              >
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
