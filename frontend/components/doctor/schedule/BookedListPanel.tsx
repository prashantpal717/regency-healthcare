"use client";

import Link from "next/link";
import { ArrowRight, ClipboardCheck, Inbox, Siren, User } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { ScheduleDay } from "@/lib/api";

interface BookedListPanelProps {
  day: ScheduleDay;
}

export function BookedListPanel({ day }: BookedListPanelProps) {
  const { t } = useI18n();
  // M19.9 fix — booked Teleconsult slots are now nested under each
  // teleconsult window; flatten them for the day's bookings list.
  const booked = day.teleconsult_windows
    .flatMap((w) => w.slots)
    .filter((s) => s.status === "BOOKED");

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <span className="h-7 w-7 rounded-lg bg-blue-500/10 flex items-center justify-center">
            <ClipboardCheck className="h-3.5 w-3.5 text-blue-600" aria-hidden />
          </span>
          {t.doctor.schedule.bookedListTitle}
          <span className="ml-auto text-[11px] tabular-nums font-medium text-muted-foreground">
            {booked.length}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent>
        {booked.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-6 text-muted-foreground">
            <Inbox className="h-8 w-8 opacity-30" aria-hidden />
            <p className="text-xs">{t.doctor.schedule.bookedListEmpty}</p>
          </div>
        ) : (
          <ul className="space-y-2" role="list">
            {booked.map((s) => (
              <li
                key={s.id}
                className={cn(
                  "rounded-md border p-3 hover:bg-muted/40 transition-colors",
                  s.is_emergency && "border-rose-300 bg-rose-50/40"
                )}
              >
                <div className="flex items-start justify-between gap-2 mb-1">
                  <div className="text-xs font-bold tabular-nums">
                    {s.start_time}
                  </div>
                  {s.is_emergency && (
                    <span className="inline-flex items-center gap-0.5 rounded-full bg-rose-600 text-white px-1.5 py-0.5 text-[10px] font-semibold">
                      <Siren className="h-2.5 w-2.5" aria-hidden />
                      {t.doctor.schedule.emergency}
                    </span>
                  )}
                </div>
                <p className="text-sm font-medium inline-flex items-center gap-1.5">
                  <User className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                  {s.patient_name}
                </p>
                {s.chief_complaint && (
                  <p className="text-[11px] text-muted-foreground mt-0.5 line-clamp-2">
                    {s.chief_complaint}
                  </p>
                )}
                {s.patient_id && (
                  <Link
                    href={`/doctor/patients/${s.patient_id}`}
                    className="mt-1.5 inline-flex items-center gap-0.5 text-[11px] font-medium text-emerald-700 hover:text-emerald-800"
                  >
                    {t.doctor.schedule.openPatient}
                    <ArrowRight className="h-3 w-3" aria-hidden />
                  </Link>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
