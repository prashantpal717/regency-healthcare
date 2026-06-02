"use client";

import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import type { ScheduleDay } from "@/lib/api";

interface WeekStripProps {
  days: ScheduleDay[];
  selectedDate: string;
  onSelect: (date: string) => void;
  /** Which mode's figures the chips summarise (M19.9 schedule fix). */
  mode: "opd" | "tele";
}

function dayNumberFromIso(iso: string): number {
  return Number(iso.slice(8, 10));
}

export function WeekStrip({ days, selectedDate, onSelect, mode }: WeekStripProps) {
  const { t } = useI18n();
  return (
    <div
      role="tablist"
      aria-label={t.doctor.schedule.week}
      className="flex gap-2 overflow-x-auto pb-2"
    >
      {days.map((d) => {
        const isSelected = d.date === selectedDate;
        return (
          <button
            key={d.date}
            role="tab"
            aria-selected={isSelected}
            onClick={() => onSelect(d.date)}
            className={cn(
              "shrink-0 min-w-[80px] sm:min-w-[96px] rounded-xl border px-3 py-2.5 text-left transition-all",
              isSelected
                ? "bg-emerald-50 border-emerald-300 ring-1 ring-emerald-300"
                : "bg-background hover:bg-muted/40",
              d.is_today && !isSelected && "border-primary/40"
            )}
          >
            <div className="flex items-baseline justify-between gap-2">
              <p
                className={cn(
                  "text-[10px] font-bold uppercase tracking-wider",
                  isSelected ? "text-emerald-700" : "text-muted-foreground"
                )}
              >
                {d.weekday_short}
                {d.is_today && (
                  <span className="ml-1 inline-block w-1.5 h-1.5 rounded-full bg-primary align-middle" aria-hidden />
                )}
              </p>
              <p className={cn(
                "text-lg font-bold tabular-nums leading-none",
                isSelected && "text-emerald-700"
              )}>
                {dayNumberFromIso(d.date)}
              </p>
            </div>
            {/* M19.9 schedule fix — chip figures follow the active calendar
                mode. OPD: capacity (blue) + booked (purple). Teleconsult:
                available (green) + booked (purple) + blocked (rose). */}
            <div className="mt-2 flex items-center gap-1.5 text-[10px]">
              {mode === "opd" ? (
                <>
                  <span className="inline-flex items-center gap-0.5 text-blue-600" title="OPD capacity">
                    <span className="w-1.5 h-1.5 rounded-full bg-blue-500" aria-hidden />
                    {d.opd_capacity}
                  </span>
                  <span className="inline-flex items-center gap-0.5 text-purple-600" title="OPD booked">
                    <span className="w-1.5 h-1.5 rounded-full bg-purple-500" aria-hidden />
                    {d.opd_booked}
                  </span>
                </>
              ) : (
                <>
                  <span className="inline-flex items-center gap-0.5 text-emerald-700" title="Teleconsult available">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" aria-hidden />
                    {d.tele_available}
                  </span>
                  <span className="inline-flex items-center gap-0.5 text-purple-600" title="Teleconsult booked">
                    <span className="w-1.5 h-1.5 rounded-full bg-purple-500" aria-hidden />
                    {d.tele_booked}
                  </span>
                  <span className="inline-flex items-center gap-0.5 text-rose-600" title="Teleconsult blocked">
                    <span className="w-1.5 h-1.5 rounded-full bg-rose-500" aria-hidden />
                    {d.tele_blocked}
                  </span>
                </>
              )}
            </div>
          </button>
        );
      })}
    </div>
  );
}
