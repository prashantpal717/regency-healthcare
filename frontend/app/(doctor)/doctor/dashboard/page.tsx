"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ClipboardList, ClipboardCheck, BedDouble, FileText } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { doctorApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { DoctorFeedbackCards } from "@/components/doctor/DoctorFeedbackCards";
import { cn } from "@/lib/utils";

export default function DoctorDashboardPage() {
  const { t, isHindi } = useI18n();
  const displayName = useAppStore((s) => s.displayName);

  const { data, isLoading } = useQuery({
    queryKey: ["doctor", "queue"],
    queryFn: doctorApi.queue,
    refetchInterval: 30_000,
    staleTime: 0,
  });

  const stats = useMemo(() => {
    const apts = data?.appointments ?? [];
    return {
      total:     apts.length,
      inConsult: apts.filter((a) => a.status === "IN_CONSULT").length,
      pending:   apts.filter((a) => a.status === "WAITING" || a.status === "ARRIVED").length,
      done:      apts.filter((a) => a.status === "DONE").length,
    };
  }, [data]);

  const showLoading = isLoading || !data;

  const KPIS = [
    { key: "todayQueue",   value: stats.total,     icon: ClipboardList,   color: "text-emerald-600", bg: "bg-emerald-500/10" },
    { key: "inConsult",    value: stats.inConsult, icon: ClipboardCheck,  color: "text-primary",     bg: "bg-primary/10"     },
    { key: "pendingNotes", value: stats.pending,   icon: FileText,        color: "text-amber-600",   bg: "bg-amber-500/10"   },
    { key: "ipdRounds",    value: 0,               icon: BedDouble,       color: "text-rose-600",    bg: "bg-rose-500/10"    },
  ] as const;

  return (
    <div className="space-y-8 max-w-6xl">
      {/* Welcome */}
      <header>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-emerald-600 mb-3">
          {t.doctor.eyebrow}
        </p>
        <h1 className={cn(
          "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
          isHindi && "font-hindi"
        )}>
          {t.doctor.dashboard.title}
          {displayName ? `, ${displayName.split(" ").slice(0, 2).join(" ")}` : ""}.
        </h1>
        <p className={cn(
          "text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl",
          isHindi && "font-hindi"
        )}>
          {t.doctor.dashboard.subtitle}
        </p>
      </header>

      {/* KPI strip */}
      <div className="grid gap-3 sm:gap-4 grid-cols-2 lg:grid-cols-4">
        {KPIS.map(({ key, value, icon: Icon, color, bg }) => (
          <Card key={key} className="hover:shadow-md transition-shadow">
            <CardContent className="p-5">
              <div className="flex items-center justify-between mb-3">
                <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
                  {t.doctor.dashboard[key]}
                </p>
                <div className={cn("h-9 w-9 rounded-lg flex items-center justify-center", bg)}>
                  <Icon className={cn("h-4 w-4", color)} aria-hidden />
                </div>
              </div>
              {showLoading ? (
                <Skeleton className="h-9 w-16" />
              ) : (
                <p className="text-3xl font-bold tabular-nums">{value}</p>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Jump to queue */}
      <Card className="bg-gradient-to-br from-emerald-500/10 via-background to-background ring-1 ring-emerald-500/20">
        <CardContent className="p-6 flex items-center justify-between flex-wrap gap-4">
          <div>
            <p className="text-sm font-semibold mb-1">{t.doctor.queue.title}</p>
            <p className="text-xs text-muted-foreground max-w-md">
              {t.doctor.queue.subtitle}
            </p>
          </div>
          <Link
            href="/doctor/queue"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-emerald-700 hover:text-emerald-800"
          >
            {t.common.viewAll}
            <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </CardContent>
      </Card>

      {/* Feedback ecosystem Phase 4 — ops flags + patient-feedback digest */}
      <DoctorFeedbackCards />
    </div>
  );
}
