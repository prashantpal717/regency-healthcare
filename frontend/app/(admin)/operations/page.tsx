"use client";

import { useState, useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  TrendingUp, TrendingDown, Minus, AlertTriangle,
  CheckCircle, AlertCircle, RefreshCw, Activity,
  Bed, Users, HeartPulse, Stethoscope,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  operationsApi, hospitalsApi, ipdPortalApi,
  type OperationsMetric, type OperationsAlert, type DepartmentLoad,
  type HospitalSummary,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const REFETCH_MS = 30_000;

// ── Utilities ─────────────────────────────────────────────────────────────────
function loadColor(pct: number): { text: string; bar: string } {
  if (pct >= 85) return { text: "text-red-600", bar: "bg-red-500" };
  if (pct >= 70) return { text: "text-amber-600", bar: "bg-amber-500" };
  return { text: "text-green-600", bar: "bg-green-500" };
}

// ── Animated number counter ───────────────────────────────────────────────────
function useAnimatedNumber(target: number, durationMs = 600): number {
  const [value, setValue] = useState(target);
  useEffect(() => {
    const start = performance.now();
    const from = value;
    const delta = target - from;
    if (delta === 0) return;
    let raf = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setValue(Math.round(from + delta * eased));
      if (t < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target]);
  return value;
}

// ── Donut progress (SVG) ──────────────────────────────────────────────────────
function Donut({ value, max = 100, size = 64, stroke = 8, color }: {
  value: number; max?: number; size?: number; stroke?: number; color: string;
}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.min(1, Math.max(0, value / max));
  const offset = c * (1 - pct);
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none"
        className="stroke-muted" strokeWidth={stroke} />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none"
        className={color} strokeWidth={stroke}
        strokeDasharray={c} strokeDashoffset={offset}
        strokeLinecap="round"
        style={{ transition: "stroke-dashoffset 0.7s ease-out" }}
        transform={`rotate(-90 ${size / 2} ${size / 2})`} />
    </svg>
  );
}

function TrendBadge({ trend }: { trend: OperationsMetric["trend"] }) {
  if (trend === "up")    return <TrendingUp   className="h-4 w-4 text-red-500" aria-label="trending up" />;
  if (trend === "down")  return <TrendingDown className="h-4 w-4 text-green-600" aria-label="trending down" />;
  return                       <Minus         className="h-4 w-4 text-muted-foreground" aria-label="stable" />;
}

// ── KPI cards (specialised per metric) ────────────────────────────────────────
const ICONS: Record<string, typeof Bed> = {
  bed_occupancy: Bed,
  opd_queue: Users,
  icu_availability: HeartPulse,
  surgeries_today: Stethoscope,
};

function BedOccupancyCard({ metric }: { metric: OperationsMetric }) {
  const total = metric.value_total ?? 0;
  const pct = total ? Math.round((metric.value_current / total) * 100) : 0;
  const animated = useAnimatedNumber(pct);
  const color = loadColor(pct);
  return (
    <KpiShell metric={metric}>
      <div className="flex items-end justify-between gap-3">
        <div>
          <p className="text-4xl font-bold tabular-nums leading-none">{animated}%</p>
          <p className="text-xs text-muted-foreground mt-1.5">{metric.sub_label}</p>
        </div>
        <Donut value={pct} color="stroke-primary" />
      </div>
      {metric.delta_label && (
        <p className={cn("mt-3 text-xs font-medium flex items-center gap-1",
          pct >= 85 ? "text-red-600" : "text-green-600")}>
          <TrendBadge trend={metric.trend} />
          {metric.delta_label}
        </p>
      )}
    </KpiShell>
  );
}

function OpdQueueCard({ metric }: { metric: OperationsMetric }) {
  const animated = useAnimatedNumber(metric.value_current);
  // Visual fullness: arbitrary mapping — 200 is "full"
  const visualPct = Math.min(100, Math.round((metric.value_current / 200) * 100));
  return (
    <KpiShell metric={metric}>
      <p className="text-4xl font-bold tabular-nums leading-none">{animated}</p>
      <p className="text-xs text-muted-foreground mt-1.5">{metric.sub_label}</p>
      <div className="mt-4 h-1.5 rounded-full bg-muted overflow-hidden">
        <div className="h-full rounded-full bg-primary transition-all duration-700"
             style={{ width: `${visualPct}%` }} />
      </div>
      {metric.status_label && (
        <p className="mt-2.5 text-xs text-primary font-medium">{metric.status_label}</p>
      )}
    </KpiShell>
  );
}

function IcuAvailabilityCard({ metric }: { metric: OperationsMetric }) {
  const total = metric.value_total ?? 0;
  const free = metric.value_current;
  const occupied = total - free;
  const occupancyPct = total ? Math.round((occupied / total) * 100) : 0;
  const animated = useAnimatedNumber(free);
  const isCritical = metric.alert_level === "critical";
  return (
    <KpiShell metric={metric}>
      <p className={cn(
        "text-4xl font-bold tabular-nums leading-none",
        isCritical ? "text-red-600" : "text-foreground"
      )}>
        {animated}
      </p>
      <p className="text-xs text-muted-foreground mt-1.5">{metric.sub_label}</p>
      <div className="mt-4 h-1.5 rounded-full bg-muted overflow-hidden">
        <div className={cn("h-full rounded-full transition-all duration-700",
          occupancyPct >= 85 ? "bg-red-500" : occupancyPct >= 70 ? "bg-amber-500" : "bg-green-500")}
             style={{ width: `${occupancyPct}%` }} />
      </div>
      {metric.status_label && (
        <p className={cn("mt-2.5 text-xs font-medium",
          isCritical ? "text-red-600" : "text-amber-600")}>
          {metric.status_label}
        </p>
      )}
    </KpiShell>
  );
}

function SurgeriesCard({ metric }: { metric: OperationsMetric }) {
  const animated = useAnimatedNumber(metric.value_current);
  const done = metric.breakdown?.done ?? 0;
  const total = metric.value_current || 1;
  const donePct = Math.round((done / total) * 100);
  return (
    <KpiShell metric={metric}>
      <p className="text-4xl font-bold tabular-nums leading-none">{animated}</p>
      <p className="text-xs text-muted-foreground mt-1.5">{metric.sub_label}</p>
      <div className="mt-4 h-1.5 rounded-full bg-muted overflow-hidden">
        <div className="h-full rounded-full bg-green-500 transition-all duration-700"
             style={{ width: `${donePct}%` }} />
      </div>
      {metric.status_label && (
        <p className="mt-2.5 text-xs text-green-700 font-medium">{metric.status_label}</p>
      )}
    </KpiShell>
  );
}

function KpiShell({ metric, children }: { metric: OperationsMetric; children: React.ReactNode }) {
  const { t } = useI18n();
  const Icon = ICONS[metric.key] ?? Activity;
  const labelKey = metric.key as keyof typeof t.operations.metrics;
  const label = t.operations.metrics[labelKey] ?? metric.key;

  const ring =
    metric.alert_level === "critical" ? "ring-1 ring-red-200 hover:ring-red-300" :
    metric.alert_level === "warn"     ? "ring-1 ring-amber-100 hover:ring-amber-200" :
    "hover:ring-1 hover:ring-primary/20";

  return (
    <Card className={cn(
      "h-full bg-background transition-all duration-300 hover:shadow-md hover:-translate-y-0.5",
      ring
    )}>
      <CardContent className="p-5">
        <div className="flex items-center justify-between mb-3">
          <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
            {label}
          </p>
          <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center">
            <Icon className="h-4 w-4 text-primary" aria-hidden />
          </div>
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

// ── Render the right card by metric key ───────────────────────────────────────
function MetricCard({ metric }: { metric: OperationsMetric }) {
  switch (metric.key) {
    case "bed_occupancy":    return <BedOccupancyCard metric={metric} />;
    case "opd_queue":        return <OpdQueueCard metric={metric} />;
    case "icu_availability": return <IcuAvailabilityCard metric={metric} />;
    case "surgeries_today":  return <SurgeriesCard metric={metric} />;
    default:                 return <KpiShell metric={metric}>
      <p className="text-3xl font-bold tabular-nums">{metric.value_current}</p>
      {metric.sub_label && <p className="text-xs text-muted-foreground mt-1.5">{metric.sub_label}</p>}
    </KpiShell>;
  }
}

// ── AI Alert item ─────────────────────────────────────────────────────────────
function AlertItem({ alert }: { alert: OperationsAlert }) {
  const palette =
    alert.severity === "critical"
      ? { bg: "bg-red-50/80", border: "border-red-200", dot: "bg-red-500", title: "text-red-700" }
    : alert.severity === "warn"
      ? { bg: "bg-amber-50/80", border: "border-amber-200", dot: "bg-amber-500", title: "text-amber-700" }
      : { bg: "bg-emerald-50/80", border: "border-emerald-200", dot: "bg-emerald-500", title: "text-emerald-700" };

  return (
    <div className={cn(
      "rounded-xl border px-4 py-3 transition-all hover:shadow-sm",
      palette.bg, palette.border
    )}>
      <div className="flex gap-3">
        <span className={cn("mt-1.5 h-2 w-2 rounded-full shrink-0", palette.dot)}
              aria-hidden />
        <div className="min-w-0">
          {alert.title && (
            <p className={cn("font-semibold text-sm", palette.title)}>
              {alert.title}
            </p>
          )}
          <p className="text-xs text-muted-foreground leading-relaxed mt-1">
            {alert.message}
          </p>
        </div>
      </div>
    </div>
  );
}

// ── Department load row ───────────────────────────────────────────────────────
function DeptLoadRow({ dept }: { dept: DepartmentLoad }) {
  const pct = Math.min(dept.load_percent, 100);
  const color = loadColor(pct);
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between">
        <span className="text-sm font-medium truncate pr-2">{dept.department_name}</span>
        <span className={cn("text-sm font-semibold tabular-nums", color.text)}>
          {pct}%
        </span>
      </div>
      <div className="h-1.5 rounded-full bg-muted overflow-hidden">
        <div className={cn("h-full rounded-full transition-all duration-700", color.bar)}
             style={{ width: `${pct}%` }}
             role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} />
      </div>
      <p className="sr-only">
        {dept.current_patients} patients, average wait {dept.average_wait_minutes} minutes
      </p>
    </div>
  );
}

// ── Facility tabs (segmented) ─────────────────────────────────────────────────
function FacilityTabs({
  hospitals, value, onChange,
}: {
  hospitals: HospitalSummary[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div
      role="tablist"
      aria-label="Select facility"
      className="inline-flex rounded-full border bg-muted/40 p-1 shadow-sm overflow-x-auto max-w-full"
    >
      {hospitals.map((h) => {
        const active = h.id === value;
        return (
          <button
            key={h.id}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(h.id)}
            className={cn(
              "px-4 sm:px-5 py-1.5 text-sm font-medium rounded-full whitespace-nowrap transition-all",
              active
                ? "bg-background text-primary shadow-sm border border-primary/20"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            {h.city}
          </button>
        );
      })}
    </div>
  );
}

// ── Refresh countdown ─────────────────────────────────────────────────────────
function RefreshCountdown({ refetchedAt }: { refetchedAt: number }) {
  const { t } = useI18n();
  const [secs, setSecs] = useState(REFETCH_MS / 1000);
  useEffect(() => {
    setSecs(REFETCH_MS / 1000);
    const id = setInterval(() => setSecs((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [refetchedAt]);
  return (
    <span className="text-xs text-muted-foreground tabular-nums">
      {t.operations.nextRefresh} {secs}s
    </span>
  );
}

// Static fallback so the dashboard always renders the city tabs even if the
// /api/hospitals request is slow or unreachable.
const FALLBACK_HOSPITALS: HospitalSummary[] = [
  { id: "h1", name: "Regency Hospital Kanpur",    city: "Kanpur",    address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h2", name: "Regency Hospital Lucknow",   city: "Lucknow",   address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h3", name: "Regency Hospital Gorakhpur", city: "Gorakhpur", address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: false, image_url: null },
];

// ── Page ──────────────────────────────────────────────────────────────────────
function OperationsDashboardInner() {
  const { t, isHindi } = useI18n();
  // Default to Kanpur so the operations query fires on first render — never
  // wait for /api/hospitals to come back before showing data.
  const [facilityId, setFacilityId] = useState<string>("h1");

  const { data: hospitalsData } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  // Live list when available, otherwise the static set so tabs always render.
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

  const {
    data, isLoading, dataUpdatedAt, refetch, isFetching,
  } = useQuery({
    queryKey: ["operations", facilityId],
    queryFn: () => operationsApi.metrics(facilityId),
    refetchInterval: REFETCH_MS,
    enabled: !!facilityId,
    staleTime: 0,
  });

  // Treat "no data yet" as loading so the empty-state branches never flash
  // before the first response arrives.
  const showLoading = isLoading || !data;
  const metrics = data?.metrics ?? [];

  // IPD capacity tiles (Phase 3) — read straight from the live IPD analytics
  // endpoint rather than the operations metrics-sync table, so census/ALOS/
  // pending-discharges never lag behind the IPD command centre.
  const { data: ipdDashboard, isLoading: ipdLoading } = useQuery({
    queryKey: ["operations", "ipd-capacity", facilityId],
    queryFn: () => ipdPortalApi.dashboard(facilityId),
    refetchInterval: REFETCH_MS,
    enabled: !!facilityId,
    staleTime: 0,
  });
  const alerts = data?.alerts ?? [];
  const deptLoads = data?.department_loads ?? [];

  const sortedAlerts = useMemo(() => {
    const order: Record<string, number> = { critical: 0, warn: 1, ok: 2 };
    return [...alerts].sort((a, b) => (order[a.severity] ?? 3) - (order[b.severity] ?? 3));
  }, [alerts]);

  return (
    <div className="space-y-6 sm:space-y-8 pb-10">
      {/* ── Header ──────────────────────────────────────────────────────────── */}
      <header className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
            {t.operations.eyebrow}
          </p>
          <h1 className={cn(
            "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight leading-tight",
            isHindi && "font-hindi"
          )}>
            {t.operations.title}
          </h1>
          <p className={cn(
            "text-sm sm:text-base text-muted-foreground mt-3 leading-relaxed",
            isHindi && "font-hindi"
          )}>
            {t.operations.subtitle}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          {/* Live indicator */}
          <div className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-emerald-50 border border-emerald-200">
            <span className="relative flex h-2 w-2">
              <span className={cn(
                "absolute inline-flex h-full w-full rounded-full bg-emerald-500 opacity-75",
                isFetching && "animate-ping"
              )} />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
            </span>
            <span className="text-[11px] font-bold tracking-wider text-emerald-700">
              {t.operations.live}
            </span>
          </div>

          <FacilityTabs hospitals={hospitals} value={facilityId} onChange={setFacilityId} />

          <Button variant="outline" size="icon" onClick={() => refetch()}
                  disabled={isFetching} aria-label={t.operations.refresh}
                  className="shrink-0">
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </header>

      {/* Sub-bar: countdown */}
      {dataUpdatedAt > 0 && (
        <div className="flex items-center gap-3 -mt-3 sm:-mt-5">
          <RefreshCountdown refetchedAt={dataUpdatedAt} />
        </div>
      )}

      {/* ── KPI cards ───────────────────────────────────────────────────────── */}
      {showLoading ? (
        <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4"
             role="list" aria-label="Hospital KPIs">
          {metrics.map((m) => (
            <div key={m.key} role="listitem">
              <MetricCard metric={m} />
            </div>
          ))}
        </div>
      )}

      {/* ── IPD capacity (Phase 3) ─────────────────────────────────────────── */}
      <Card className="bg-background">
        <CardHeader className="pb-3">
          <CardTitle className={cn("text-base flex items-center gap-2", isHindi && "font-hindi")}>
            <span className="h-7 w-7 rounded-lg bg-fuchsia-100 flex items-center justify-center">
              <Bed className="h-3.5 w-3.5 text-fuchsia-600" aria-hidden />
            </span>
            {t.operations.ipdCapacity.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {ipdLoading || !ipdDashboard ? (
            <div className="grid gap-4 grid-cols-2 sm:grid-cols-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-16 rounded-xl" />
              ))}
            </div>
          ) : (
            <div className="grid gap-4 grid-cols-2 sm:grid-cols-4" role="list" aria-label="IPD capacity">
              <div role="listitem">
                <p className="text-xs text-muted-foreground">{t.operations.ipdCapacity.occupancy}</p>
                <p className="text-2xl font-semibold">{ipdDashboard.occupancy_pct.toFixed(0)}%</p>
              </div>
              <div role="listitem">
                <p className="text-xs text-muted-foreground">{t.operations.ipdCapacity.census}</p>
                <p className="text-2xl font-semibold">{ipdDashboard.census}</p>
              </div>
              <div role="listitem">
                <p className="text-xs text-muted-foreground">{t.operations.ipdCapacity.alos}</p>
                <p className="text-2xl font-semibold">{ipdDashboard.alos_days.toFixed(1)}d</p>
              </div>
              <div role="listitem">
                <p className="text-xs text-muted-foreground">
                  {t.operations.ipdCapacity.pendingDischarges}
                </p>
                <p className="text-2xl font-semibold">{ipdDashboard.expected_discharges_today}</p>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* ── Bottom: alerts + dept load ─────────────────────────────────────── */}
      <div className="grid gap-4 sm:gap-6 grid-cols-1 lg:grid-cols-2">
        {/* AI Alerts */}
        <Card className="bg-background">
          <CardHeader className="pb-3">
            <CardTitle className={cn(
              "text-base flex items-center gap-2",
              isHindi && "font-hindi"
            )}>
              <span className="h-7 w-7 rounded-lg bg-amber-100 flex items-center justify-center">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-600" aria-hidden />
              </span>
              {t.operations.alerts}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {showLoading ? (
              Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} className="h-20 rounded-xl" />
              ))
            ) : sortedAlerts.length === 0 ? (
              <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
                <CheckCircle className="h-4 w-4 text-green-500" aria-hidden />
                {t.operations.noAlerts}
              </div>
            ) : (
              sortedAlerts.map((a) => <AlertItem key={a.id} alert={a} />)
            )}
          </CardContent>
        </Card>

        {/* Department load */}
        <Card className="bg-background">
          <CardHeader className="pb-3">
            <CardTitle className={cn(
              "text-base flex items-center gap-2",
              isHindi && "font-hindi"
            )}>
              <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
                <Activity className="h-3.5 w-3.5 text-primary" aria-hidden />
              </span>
              {t.operations.departmentLoad}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {showLoading
              ? Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-8 rounded" />)
              : deptLoads.length === 0
              ? <p className="text-sm text-muted-foreground">No department data</p>
              : deptLoads
                  .slice()
                  .sort((a, b) => b.load_percent - a.load_percent)
                  .map((d) => <DeptLoadRow key={d.department_name} dept={d} />)
            }
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function OperationsDashboardPage() {
  return (
    <AdminGuard allow={["admin"]} portal="operations">
      <OperationsDashboardInner />
    </AdminGuard>
  );
}
