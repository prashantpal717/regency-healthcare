"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CalendarDays, ChevronLeft, ChevronRight, Lock, RefreshCw,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { scheduleApi } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { ScheduleStats } from "@/components/doctor/schedule/ScheduleStats";
import { WeekStrip } from "@/components/doctor/schedule/WeekStrip";
import { SlotGrid } from "@/components/doctor/schedule/SlotGrid";
import { BookedListPanel } from "@/components/doctor/schedule/BookedListPanel";
// M19.9 P2A — doctor self-service availability editor tab.
import { AvailabilityEditor } from "@/components/doctor/schedule/AvailabilityEditor";
import { BlockTimeModal } from "@/components/doctor/schedule/BlockTimeModal";

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function startOfWeekMonday(date: Date): Date {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  const dow = d.getDay();
  const diff = dow === 0 ? -6 : 1 - dow;
  d.setDate(d.getDate() + diff);
  return d;
}

function isoOnly(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function formatRange(startIso: string, endIso: string): string {
  const start = new Date(startIso);
  const end = new Date(endIso);
  const fmt = (d: Date) =>
    d.toLocaleDateString(undefined, {
      day: "numeric",
      month: "short",
      ...(start.getFullYear() !== end.getFullYear() ? { year: "numeric" } : {}),
    });
  return `${fmt(start)} – ${fmt(end)}`;
}

export default function DoctorSchedulePage() {
  const { t, isHindi } = useI18n();

  const [weekStart, setWeekStart] = useState<string>(() =>
    isoOnly(startOfWeekMonday(new Date()))
  );
  const [selectedDate, setSelectedDate] = useState<string>(() => todayIso());
  const [blockModalOpen, setBlockModalOpen] = useState(false);
  // M19.9 P2A — "week" = the existing day-grid view; "availability" = the
  // new weekly-template editor.
  const [view, setView] = useState<"week" | "availability">("week");
  // M19.9 schedule fix — Week View splits into OPD vs Teleconsult calendars.
  const [calMode, setCalMode] = useState<"opd" | "tele">("opd");

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["doctor", "schedule", weekStart],
    queryFn: () => scheduleApi.get(weekStart),
    refetchInterval: 60_000,
    staleTime: 0,
  });

  // When week changes, default the selected day to today (if it's in that
  // week) or to the first day of the week.
  useEffect(() => {
    if (!data) return;
    const inWeek = data.days.some((d) => d.date === selectedDate);
    if (!inWeek) {
      const todayInWeek = data.days.find((d) => d.is_today);
      setSelectedDate(todayInWeek?.date ?? data.days[0].date);
    }
  }, [data, selectedDate]);

  const selectedDay = useMemo(
    () => data?.days.find((d) => d.date === selectedDate) ?? null,
    [data, selectedDate]
  );

  function shiftWeek(deltaDays: number) {
    const d = new Date(weekStart);
    d.setDate(d.getDate() + deltaDays);
    setWeekStart(isoOnly(startOfWeekMonday(d)));
  }

  function jumpToToday() {
    setWeekStart(isoOnly(startOfWeekMonday(new Date())));
    setSelectedDate(todayIso());
  }

  return (
    <div className="space-y-6 sm:space-y-8 max-w-7xl">
      {/* Header */}
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-emerald-600 mb-3">
            {t.doctor.eyebrow}
          </p>
          <h1
            className={cn(
              "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
              isHindi && "font-hindi"
            )}
          >
            {t.doctor.schedule.title}
          </h1>
          <p
            className={cn(
              "text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl",
              isHindi && "font-hindi"
            )}
          >
            {t.doctor.schedule.subtitle}
          </p>
        </div>

        {view === "week" && (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="icon"
              onClick={() => refetch()}
              disabled={isFetching}
              aria-label="Refresh"
            >
              <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
            </Button>
            <Button
              onClick={() => setBlockModalOpen(true)}
              className="bg-rose-600 hover:bg-rose-700"
            >
              <Lock className="h-4 w-4 mr-1.5" aria-hidden />
              {t.doctor.schedule.blockTime}
            </Button>
          </div>
        )}
      </header>

      {/* View tabs — Week grid vs Availability editor (M19.9 P2A) */}
      <div className="inline-flex rounded-lg border bg-muted/40 p-1">
        {(["week", "availability"] as const).map((v) => (
          <button
            key={v}
            type="button"
            onClick={() => setView(v)}
            className={cn(
              "px-3 sm:px-4 py-1.5 rounded-md text-sm font-medium transition-colors",
              view === v
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {v === "week" ? t.doctor.schedule.tabWeek : t.doctor.schedule.tabAvailability}
          </button>
        ))}
      </div>

      {view === "availability" && <AvailabilityEditor />}

      {view === "week" && (
        <>{/* ── Week-grid view ────────────────────────────────────── */}

      {/* OPD / Teleconsult calendar toggle (M19.9 schedule fix) */}
      <div className="inline-flex rounded-lg border bg-muted/40 p-1">
        {(["opd", "tele"] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setCalMode(m)}
            className={cn(
              "px-3 sm:px-4 py-1.5 rounded-md text-sm font-medium transition-colors",
              calMode === m
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
            aria-pressed={calMode === m}
          >
            {m === "opd" ? t.doctor.schedule.calOpd : t.doctor.schedule.calTele}
          </button>
        ))}
      </div>

      {/* Week navigation */}
      <Card>
        <CardContent className="p-4 sm:p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => shiftWeek(-7)}
              disabled={isFetching}
            >
              <ChevronLeft className="h-4 w-4 mr-1" aria-hidden />
              {t.doctor.schedule.previous}
            </Button>
            <div className="flex items-center gap-3 min-w-0">
              <CalendarDays className="h-4 w-4 text-primary shrink-0" aria-hidden />
              <span className="font-semibold tabular-nums text-sm sm:text-base truncate">
                {data ? formatRange(data.start_date, data.end_date) : "—"}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={jumpToToday}
                className="hidden sm:inline-flex"
              >
                {t.doctor.schedule.today}
              </Button>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => shiftWeek(7)}
              disabled={isFetching}
            >
              {t.doctor.schedule.next}
              <ChevronRight className="h-4 w-4 ml-1" aria-hidden />
            </Button>
          </div>

          {isLoading || !data ? (
            <Skeleton className="h-20 rounded-lg" />
          ) : (
            <WeekStrip
              days={data.days}
              selectedDate={selectedDate}
              onSelect={setSelectedDate}
              mode={calMode}
            />
          )}
        </CardContent>
      </Card>

      {/* Stats */}
      {isLoading || !data ? (
        <div className="grid gap-3 grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      ) : (
        <ScheduleStats day={selectedDay} mode={calMode} />
      )}

      {/* Slots + booked list */}
      <div className="grid gap-4 lg:gap-6 lg:grid-cols-[1fr_320px]">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex items-center gap-2">
              <CalendarDays className="h-4 w-4 text-emerald-700" aria-hidden />
              {selectedDay
                ? new Date(selectedDay.date).toLocaleDateString(undefined, {
                    weekday: "long", day: "numeric", month: "long",
                  })
                : ""}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {!selectedDay ? (
              <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
                {Array.from({ length: 12 }).map((_, i) => (
                  <Skeleton key={i} className="h-20 rounded-lg" />
                ))}
              </div>
            ) : (
              <SlotGrid day={selectedDay} mode={calMode} />
            )}
          </CardContent>
        </Card>

        {selectedDay && (
          <div className="lg:sticky lg:top-16 self-start">
            <BookedListPanel day={selectedDay} />
          </div>
        )}
      </div>
      </>
      )}

      <BlockTimeModal
        open={blockModalOpen}
        onOpenChange={setBlockModalOpen}
        defaultDate={selectedDate}
      />
    </div>
  );
}
