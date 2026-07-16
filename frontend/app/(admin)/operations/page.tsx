"use client";

/**
 * Operations Command Centre home — `/operations`.
 *
 * Leadership single-pane-of-glass over the whole network: cross-facility
 * band, headline KPIs, census/occupancy trends, patient-flow funnel,
 * department heat list, live IPD capacity, service-line tiles and the
 * finance pulse, plus a preview of the top active alerts.
 *
 * Data: React Query `["operations", "dashboard", facilityId]` against
 * `GET /api/operations/dashboard`, polling every 30s (documented staff
 * interval). Extended panels are optional in the payload — each section
 * renders only when its data is present, so the page degrades gracefully
 * against a backend that hasn't implemented a panel yet.
 *
 * Access: `<AdminGuard allow={["admin"]}>` (UX-level; the API enforces
 * roles server-side).
 */

import { useState, useEffect, useMemo } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Activity, AlertTriangle, ArrowRight, Bed, CheckCircle, LineChart, RefreshCw,
  Waypoints,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  operationsApi, hospitalsApi, ipdPortalApi,
  type HospitalSummary,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { AreaChart, PALETTE } from "@/components/analytics/charts";
import { MetricCard } from "@/components/operations/kpi-cards";
import { NetworkBand, FlowFunnel } from "@/components/operations/panels";
import { ServiceLinesStrip, FinancePulseCard } from "@/components/operations/service-lines";
import { AlertPreviewItem } from "@/components/operations/alert-cards";
import {
  DeptLoadRow, FacilityTabs, LiveBadge, OPS_REFETCH_MS, RefreshCountdown,
} from "@/components/operations/shared";
import { cn } from "@/lib/utils";

// Static fallback so the dashboard always renders the city tabs even if the
// /api/hospitals request is slow or unreachable.
const FALLBACK_HOSPITALS: HospitalSummary[] = [
  { id: "h1", name: "Regency Hospital Kanpur",    city: "Kanpur",    address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h2", name: "Regency Hospital Lucknow",   city: "Lucknow",   address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h3", name: "Regency Hospital Gorakhpur", city: "Gorakhpur", address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: false, image_url: null },
];

/** Section heading with the standard icon-chip treatment. */
function PanelTitle({ icon: Icon, children, tint = "bg-primary/10 text-primary" }: {
  icon: typeof Activity;
  children: React.ReactNode;
  tint?: string;
}) {
  const { isHindi } = useI18n();
  return (
    <CardTitle className={cn("text-base flex items-center gap-2", isHindi && "font-hindi")}>
      <span className={cn("h-7 w-7 rounded-lg flex items-center justify-center", tint.split(" ")[0])}>
        <Icon className={cn("h-3.5 w-3.5", tint.split(" ")[1])} aria-hidden />
      </span>
      {children}
    </CardTitle>
  );
}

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
    queryKey: ["operations", "dashboard", facilityId],
    queryFn: () => operationsApi.dashboard(facilityId),
    refetchInterval: OPS_REFETCH_MS,
    enabled: !!facilityId,
    staleTime: 0,
  });

  // Treat "no data yet" as loading so the empty-state branches never flash
  // before the first response arrives.
  const showLoading = isLoading || !data;
  const metrics = data?.metrics ?? [];
  const deptLoads = data?.department_loads ?? [];

  // IPD capacity tiles — read straight from the live IPD analytics endpoint
  // rather than the operations sync table, so census/ALOS/pending-discharges
  // never lag behind the IPD command centre.
  const { data: ipdDashboard, isLoading: ipdLoading } = useQuery({
    queryKey: ["operations", "ipd-capacity", facilityId],
    queryFn: () => ipdPortalApi.dashboard(facilityId),
    refetchInterval: OPS_REFETCH_MS,
    enabled: !!facilityId,
    staleTime: 0,
  });

  // Home page previews the top active alerts; the full lifecycle lives in
  // /operations/alerts.
  const topAlerts = useMemo(() => {
    const order: Record<string, number> = { critical: 0, warn: 1, ok: 2 };
    return (data?.alerts ?? [])
      .filter((a) => a.status !== "resolved")
      .sort((a, b) => (order[a.severity] ?? 3) - (order[b.severity] ?? 3))
      .slice(0, 3);
  }, [data?.alerts]);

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
          <LiveBadge isFetching={isFetching} />
          <FacilityTabs hospitals={hospitals} value={facilityId} onChange={setFacilityId} />
          <Button variant="outline" size="icon" onClick={() => refetch()}
                  disabled={isFetching} aria-label={t.operations.refresh}
                  className="shrink-0">
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </header>

      {dataUpdatedAt > 0 && (
        <div className="flex items-center gap-3 -mt-3 sm:-mt-5">
          <RefreshCountdown refetchedAt={dataUpdatedAt} />
        </div>
      )}

      {/* ── Network overview ────────────────────────────────────────────────── */}
      {data?.network && data.network.length > 0 && (
        <NetworkBand facilities={data.network} activeId={facilityId} onSelect={setFacilityId} />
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

      {/* ── Trends: 24h census + 7-day occupancy ────────────────────────────── */}
      {(data?.census_24h || data?.occupancy_7d) && (
        <div className="grid gap-4 sm:gap-6 grid-cols-1 lg:grid-cols-2">
          {data?.census_24h && (
            <Card className="bg-background">
              <CardHeader className="pb-3">
                <PanelTitle icon={LineChart}>{t.operations.charts.census24h}</PanelTitle>
              </CardHeader>
              <CardContent>
                <AreaChart data={data.census_24h} color={PALETTE[0]} height={180} />
              </CardContent>
            </Card>
          )}
          {data?.occupancy_7d && (
            <Card className="bg-background">
              <CardHeader className="pb-3">
                <PanelTitle icon={LineChart}>{t.operations.charts.occupancy7d}</PanelTitle>
              </CardHeader>
              <CardContent>
                <AreaChart data={data.occupancy_7d} color={PALETTE[1]} height={180} />
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* ── Patient flow + department heat ──────────────────────────────────── */}
      <div className="grid gap-4 sm:gap-6 grid-cols-1 lg:grid-cols-2">
        {data?.flow && data.flow.length > 0 && (
          <Card className="bg-background">
            <CardHeader className="pb-3">
              <PanelTitle icon={Waypoints}>{t.operations.flow.title}</PanelTitle>
            </CardHeader>
            <CardContent>
              <FlowFunnel stages={data.flow} />
            </CardContent>
          </Card>
        )}

        <Card className="bg-background">
          <CardHeader className="pb-3">
            <PanelTitle icon={Activity}>{t.operations.departmentLoad}</PanelTitle>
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

      {/* ── IPD capacity (live from the IPD portal) ─────────────────────────── */}
      <Card className="bg-background">
        <CardHeader className="pb-3">
          <PanelTitle icon={Bed} tint="bg-fuchsia-100 text-fuchsia-600">
            {t.operations.ipdCapacity.title}
          </PanelTitle>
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

      {/* ── Service lines (cross-portal) ────────────────────────────────────── */}
      {data?.service_lines && (
        <section aria-label={t.operations.serviceLines.title} className="space-y-3">
          <h2 className="text-sm font-semibold tracking-wide">{t.operations.serviceLines.title}</h2>
          <ServiceLinesStrip lines={data.service_lines} />
        </section>
      )}

      {/* ── Finance pulse + top alerts ──────────────────────────────────────── */}
      <div className="grid gap-4 sm:gap-6 grid-cols-1 lg:grid-cols-2">
        {data?.finance && <FinancePulseCard finance={data.finance} />}

        <Card className="bg-background">
          <CardHeader className="pb-3 flex-row items-center justify-between space-y-0">
            <PanelTitle icon={AlertTriangle} tint="bg-amber-100 text-amber-600">
              {t.operations.alerts}
            </PanelTitle>
            <Button variant="ghost" size="sm" asChild className="text-primary">
              <Link href="/operations/alerts">
                {t.operations.alertCentre.openCentre}
                <ArrowRight className="ml-1 h-3.5 w-3.5" aria-hidden />
              </Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {showLoading ? (
              Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} className="h-20 rounded-xl" />
              ))
            ) : topAlerts.length === 0 ? (
              <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
                <CheckCircle className="h-4 w-4 text-green-500" aria-hidden />
                {t.operations.noAlerts}
              </div>
            ) : (
              topAlerts.map((a) => <AlertPreviewItem key={a.id} alert={a} />)
            )}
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
