"use client";

/**
 * Capacity & Patient Flow — `/operations/flow`.
 *
 * Operational drill-down for the day: ward-level bed board, the evening
 * capacity forecast (expected discharges vs admissions), the emergency
 * department snapshot, and operating-theatre utilisation.
 *
 * Data: shares React Query `["operations", "dashboard", facilityId]` with
 * the command-centre home (one payload, one 30s poll, one cache entry).
 * Every panel is optional in the payload and hides when absent.
 *
 * Access: `<AdminGuard allow={["admin"]}>` (UX-level; API enforces roles).
 */

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Ambulance, BedDouble, CalendarClock, RefreshCw, Slice, Timer,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, operationsApi,
  type HospitalSummary, type OpsTheatre, type OpsWardOccupancy,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import {
  FacilityTabs, LiveBadge, OPS_REFETCH_MS, loadColor, useAnimatedNumber,
} from "@/components/operations/shared";
import { cn } from "@/lib/utils";

const FALLBACK_HOSPITALS: HospitalSummary[] = [
  { id: "h1", name: "Regency Hospital Kanpur",    city: "Kanpur",    address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h2", name: "Regency Hospital Lucknow",   city: "Lucknow",   address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h3", name: "Regency Hospital Gorakhpur", city: "Gorakhpur", address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: false, image_url: null },
];

// Bed-state encoding: occupied = brand blue (activity, not badness), cleaning
// = amber (transitional), blocked = slate (out of service), free = track.
const BED_SEGMENTS = [
  { key: "occupied" as const, className: "bg-primary" },
  { key: "cleaning" as const, className: "bg-amber-400" },
  { key: "blocked" as const,  className: "bg-slate-400" },
];

function WardRow({ ward }: { ward: OpsWardOccupancy }) {
  const { t } = useI18n();
  const w = t.operations.flowPage.wards;
  const free = ward.total_beds - ward.occupied - ward.cleaning - ward.blocked;
  const pct = Math.round((ward.occupied / ward.total_beds) * 100);
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between">
        <span className="text-sm font-medium">{ward.ward}</span>
        <span className="text-xs text-muted-foreground tabular-nums">
          {ward.occupied}/{ward.total_beds} {w.beds} ·{" "}
          <span className={cn("font-semibold", loadColor(pct).text)}>{pct}%</span>
        </span>
      </div>
      <div className="flex h-2.5 rounded-full bg-muted overflow-hidden gap-px"
           role="img"
           aria-label={`${ward.ward}: ${ward.occupied} ${w.occupied}, ${ward.cleaning} ${w.cleaning}, ${ward.blocked} ${w.blocked}, ${free} ${w.free}`}>
        {BED_SEGMENTS.map(({ key, className }) =>
          ward[key] > 0 ? (
            <div key={key} className={cn("h-full transition-all duration-700", className)}
                 style={{ width: `${(ward[key] / ward.total_beds) * 100}%` }} />
          ) : null
        )}
      </div>
    </div>
  );
}

const THEATRE_STATUS_STYLES: Record<OpsTheatre["status"], string> = {
  in_use:      "bg-primary/10 text-primary border-primary/20",
  turnover:    "bg-amber-100 text-amber-700 border-amber-200",
  idle:        "bg-emerald-100 text-emerald-700 border-emerald-200",
  maintenance: "bg-slate-100 text-slate-600 border-slate-200",
};

function TheatreChip({ theatre }: { theatre: OpsTheatre }) {
  const { t } = useI18n();
  const ot = t.operations.flowPage.ot;
  return (
    <div className="rounded-xl border bg-background p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-semibold">{theatre.theatre}</p>
        <span className={cn(
          "text-[10px] font-semibold uppercase tracking-wide rounded-full border px-2 py-0.5",
          THEATRE_STATUS_STYLES[theatre.status]
        )}>
          {ot.statuses[theatre.status]}
        </span>
      </div>
      <p className="text-xs text-muted-foreground mt-1.5 truncate min-h-4">
        {theatre.current_case ?? "—"}
      </p>
      <div className="mt-2 h-1.5 rounded-full bg-muted overflow-hidden">
        <div className="h-full rounded-full bg-primary transition-all duration-700"
             style={{ width: `${theatre.utilisation_pct}%` }} />
      </div>
      <p className="text-[11px] text-muted-foreground mt-1 tabular-nums">
        {ot.utilisation}: {theatre.utilisation_pct}%
      </p>
    </div>
  );
}

function Stat({ label, value, valueClass }: { label: string; value: string | number; valueClass?: string }) {
  return (
    <div>
      <p className={cn("text-2xl font-bold tabular-nums leading-none", valueClass)}>{value}</p>
      <p className="text-xs text-muted-foreground mt-1.5">{label}</p>
    </div>
  );
}

function PanelTitle({ icon: Icon, children }: { icon: typeof Timer; children: React.ReactNode }) {
  const { isHindi } = useI18n();
  return (
    <CardTitle className={cn("text-base flex items-center gap-2", isHindi && "font-hindi")}>
      <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
        <Icon className="h-3.5 w-3.5 text-primary" aria-hidden />
      </span>
      {children}
    </CardTitle>
  );
}

function FlowPageInner() {
  const { t, isHindi } = useI18n();
  const p = t.operations.flowPage;
  const [facilityId, setFacilityId] = useState<string>("h1");

  const { data: hospitalsData } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });
  const hospitals =
    hospitalsData && hospitalsData.length > 0 ? hospitalsData : FALLBACK_HOSPITALS;

  // If the live list arrives and our id isn't in it, snap to the first one.
  useEffect(() => {
    if (
      hospitalsData &&
      hospitalsData.length > 0 &&
      !hospitalsData.some((h) => h.id === facilityId)
    ) {
      setFacilityId(hospitalsData[0].id);
    }
  }, [hospitalsData, facilityId]);

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["operations", "dashboard", facilityId],
    queryFn: () => operationsApi.dashboard(facilityId),
    refetchInterval: OPS_REFETCH_MS,
    enabled: !!facilityId,
    staleTime: 0,
  });

  const netFree = useAnimatedNumber(data?.forecast?.net_free_beds_evening ?? 0);
  const showLoading = isLoading || !data;

  return (
    <div className="space-y-6 pb-10">
      {/* ── Header ──────────────────────────────────────────────────────────── */}
      <header className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
            {t.operations.eyebrow}
          </p>
          <h1 className={cn(
            "text-2xl sm:text-3xl font-bold tracking-tight leading-tight",
            isHindi && "font-hindi"
          )}>
            {p.title}
          </h1>
          <p className={cn(
            "text-sm sm:text-base text-muted-foreground mt-3 leading-relaxed",
            isHindi && "font-hindi"
          )}>
            {p.subtitle}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 shrink-0">
          <LiveBadge isFetching={isFetching} />
          <FacilityTabs hospitals={hospitals} value={facilityId} onChange={setFacilityId} />
          <Button variant="outline" size="icon" onClick={() => refetch()}
                  disabled={isFetching} aria-label={t.operations.refresh} className="shrink-0">
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </header>

      {showLoading ? (
        <div className="grid gap-4 grid-cols-1 lg:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-64 rounded-xl" />
          ))}
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:gap-6 grid-cols-1 lg:grid-cols-2">
            {/* ── Ward bed board ──────────────────────────────────────────── */}
            {data.wards && data.wards.length > 0 && (
              <Card className="bg-background">
                <CardHeader className="pb-3">
                  <PanelTitle icon={BedDouble}>{p.wards.title}</PanelTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  {data.wards.map((w) => <WardRow key={w.ward} ward={w} />)}
                  {/* Legend — bed-state identity is never color-alone */}
                  <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-[11px] text-muted-foreground">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-primary" aria-hidden />{p.wards.occupied}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-amber-400" aria-hidden />{p.wards.cleaning}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-slate-400" aria-hidden />{p.wards.blocked}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-muted border" aria-hidden />{p.wards.free}
                    </span>
                  </div>
                </CardContent>
              </Card>
            )}

            {/* ── Evening forecast ────────────────────────────────────────── */}
            {data.forecast && (
              <Card className="bg-background">
                <CardHeader className="pb-3">
                  <PanelTitle icon={CalendarClock}>{p.forecast.title}</PanelTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-4">
                    <Stat label={p.forecast.discharges} value={data.forecast.expected_discharges}
                          valueClass="text-emerald-600" />
                    <Stat label={p.forecast.admissions} value={data.forecast.expected_admissions} />
                  </div>
                  <div className="mt-5 rounded-xl border bg-muted/30 p-4">
                    <p className="text-3xl font-bold tabular-nums leading-none">{netFree}</p>
                    <p className="text-xs text-muted-foreground mt-1.5">{p.forecast.netFree}</p>
                  </div>
                  <p className="mt-3 text-xs text-muted-foreground">
                    {p.forecast.confidence}:{" "}
                    <span className="font-semibold text-foreground tabular-nums">
                      {data.forecast.confidence_pct}%
                    </span>
                  </p>
                </CardContent>
              </Card>
            )}
          </div>

          {/* ── Emergency department ────────────────────────────────────────── */}
          {data.ed && (
            <Card className="bg-background">
              <CardHeader className="pb-3">
                <PanelTitle icon={Ambulance}>{p.ed.title}</PanelTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                  <Stat label={p.ed.waiting} value={data.ed.waiting} />
                  <Stat label={p.ed.avgWait} value={`${data.ed.avg_wait_minutes} min`} />
                  <Stat label={p.ed.boarding} value={data.ed.boarding}
                        valueClass={data.ed.boarding > 2 ? "text-amber-600" : undefined} />
                  <Stat label={p.ed.ambulances} value={data.ed.ambulances_enroute} />
                </div>
                <div className="mt-5">
                  <p className="text-xs font-medium text-muted-foreground mb-2">{p.ed.triageMix}</p>
                  <div className="flex flex-wrap gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-red-100 text-red-700 px-3 py-1 text-xs font-semibold tabular-nums">
                      {p.ed.critical}: {data.ed.triage_critical}
                    </span>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 text-amber-700 px-3 py-1 text-xs font-semibold tabular-nums">
                      {p.ed.urgent}: {data.ed.triage_urgent}
                    </span>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 text-emerald-700 px-3 py-1 text-xs font-semibold tabular-nums">
                      {p.ed.standard}: {data.ed.triage_standard}
                    </span>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Operating theatres ──────────────────────────────────────────── */}
          {data.ot && (
            <Card className="bg-background">
              <CardHeader className="pb-3">
                <PanelTitle icon={Slice}>{p.ot.title}</PanelTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-3 gap-4 mb-5">
                  <Stat label={p.ot.utilisation} value={`${data.ot.utilisation_pct}%`}
                        valueClass={loadColor(data.ot.utilisation_pct).text} />
                  <Stat label={p.ot.cases} value={`${data.ot.cases_done}/${data.ot.cases_total}`} />
                  <Stat label={p.ot.turnover} value={`${data.ot.avg_turnover_minutes} min`} />
                </div>
                <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
                  {data.ot.theatres.map((th) => <TheatreChip key={th.theatre} theatre={th} />)}
                </div>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

export default function CapacityFlowPage() {
  return (
    <AdminGuard allow={["admin"]} portal="operations">
      <FlowPageInner />
    </AdminGuard>
  );
}
