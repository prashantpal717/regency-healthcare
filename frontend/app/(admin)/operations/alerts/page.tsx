"use client";

/**
 * Alert Action Centre — `/operations/alerts`.
 *
 * Working queue for operational alerts with the full lifecycle
 * (new → acknowledged → resolved), assignment, and HITL-gated AI
 * recommendations. Resolved alerts drop into a history section so the
 * board shows work being closed, not just raised.
 *
 * Data: shares React Query `["operations", "dashboard", facilityId]` with
 * the command-centre home (same payload, same 30s poll), so both pages stay
 * in sync from one cache entry. Mutations invalidate that key.
 *
 * Access: `<AdminGuard allow={["admin"]}>` (UX-level; API enforces roles).
 */

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle, RefreshCw } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, operationsApi,
  type HospitalSummary, type OpsAlertAction, type OpsAlertDetail,
  type OpsRecommendationDecision,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { AlertActionCard } from "@/components/operations/alert-cards";
import {
  FacilityTabs, LiveBadge, OPS_REFETCH_MS, SEVERITY_STYLES,
} from "@/components/operations/shared";
import { cn } from "@/lib/utils";

const FALLBACK_HOSPITALS: HospitalSummary[] = [
  { id: "h1", name: "Regency Hospital Kanpur",    city: "Kanpur",    address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h2", name: "Regency Hospital Lucknow",   city: "Lucknow",   address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: true,  image_url: null },
  { id: "h3", name: "Regency Hospital Gorakhpur", city: "Gorakhpur", address: "", phone: "", emergency_phone: "", total_beds: 0, icu_beds: 0, established_year: null, nabh_accredited: false, image_url: null },
];

type SeverityFilter = "all" | "critical" | "warn" | "ok";

const SEVERITY_ORDER: Record<string, number> = { critical: 0, warn: 1, ok: 2 };

function AlertCentreInner() {
  const { t, isHindi } = useI18n();
  const c = t.operations.alertCentre;
  const queryClient = useQueryClient();
  const [facilityId, setFacilityId] = useState<string>("h1");
  const [filter, setFilter] = useState<SeverityFilter>("all");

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

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["operations", "dashboard", facilityId] });

  const actionMutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: OpsAlertAction }) =>
      operationsApi.updateAlert(id, { action }),
    onSettled: invalidate,
  });

  const decideMutation = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: OpsRecommendationDecision }) =>
      operationsApi.decideRecommendation(id, decision),
    onSettled: invalidate,
  });

  const alerts: OpsAlertDetail[] = useMemo(() => data?.alerts ?? [], [data?.alerts]);

  const active = useMemo(
    () =>
      alerts
        .filter((a) => a.status !== "resolved")
        .filter((a) => filter === "all" || a.severity === filter)
        .sort((a, b) => (SEVERITY_ORDER[a.severity] ?? 3) - (SEVERITY_ORDER[b.severity] ?? 3)),
    [alerts, filter]
  );
  const resolved = useMemo(
    () => alerts.filter((a) => a.status === "resolved"),
    [alerts]
  );

  const counts = useMemo(() => {
    const activeAll = alerts.filter((a) => a.status !== "resolved");
    return {
      all: activeAll.length,
      critical: activeAll.filter((a) => a.severity === "critical").length,
      warn: activeAll.filter((a) => a.severity === "warn").length,
      ok: activeAll.filter((a) => a.severity === "ok").length,
    };
  }, [alerts]);

  function handleAction(id: string, action: OpsAlertAction) {
    actionMutation.mutate({ id, action });
  }
  function handleDecide(id: string, decision: OpsRecommendationDecision) {
    decideMutation.mutate({ id, decision });
  }

  const busyId = actionMutation.isPending
    ? actionMutation.variables?.id
    : decideMutation.isPending
    ? decideMutation.variables?.id
    : undefined;

  const filters: { key: SeverityFilter; label: string; count: number }[] = [
    { key: "all",      label: c.filters.all,      count: counts.all },
    { key: "critical", label: c.filters.critical, count: counts.critical },
    { key: "warn",     label: c.filters.warn,     count: counts.warn },
    { key: "ok",       label: c.filters.ok,       count: counts.ok },
  ];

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
            {c.title}
          </h1>
          <p className={cn(
            "text-sm sm:text-base text-muted-foreground mt-3 leading-relaxed",
            isHindi && "font-hindi"
          )}>
            {c.subtitle}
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

      {/* ── Severity filter chips ───────────────────────────────────────────── */}
      <div role="tablist" aria-label={c.title} className="flex flex-wrap gap-2">
        {filters.map((f) => {
          const activeChip = filter === f.key;
          const sev = f.key !== "all" ? SEVERITY_STYLES[f.key] : null;
          return (
            <button
              key={f.key}
              role="tab"
              aria-selected={activeChip}
              onClick={() => setFilter(f.key)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-all",
                activeChip
                  ? "bg-primary text-primary-foreground border-primary shadow-sm"
                  : "bg-background text-muted-foreground hover:text-foreground"
              )}
            >
              {sev && <span className={cn("h-2 w-2 rounded-full", activeChip ? "bg-primary-foreground" : sev.dot)} aria-hidden />}
              {f.label}
              <span className="tabular-nums">({f.count})</span>
            </button>
          );
        })}
      </div>

      {/* ── Active queue ────────────────────────────────────────────────────── */}
      <section aria-label={c.title} className="space-y-3">
        {isLoading || !data ? (
          Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-36 rounded-xl" />
          ))
        ) : active.length === 0 ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground rounded-xl border bg-background px-4 py-8 justify-center">
            <CheckCircle className="h-4 w-4 text-green-500" aria-hidden />
            {c.empty}
          </div>
        ) : (
          active.map((a) => (
            <AlertActionCard
              key={a.id}
              alert={a}
              busy={busyId === a.id}
              onAction={handleAction}
              onDecide={handleDecide}
            />
          ))
        )}
      </section>

      {/* ── Resolved history ────────────────────────────────────────────────── */}
      {resolved.length > 0 && (
        <section aria-label={c.history} className="space-y-3">
          <h2 className="text-sm font-semibold tracking-wide flex items-center gap-2 text-muted-foreground">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
            {c.history} ({resolved.length})
          </h2>
          {resolved.map((a) => (
            <AlertActionCard
              key={a.id}
              alert={a}
              busy={busyId === a.id}
              onAction={handleAction}
              onDecide={handleDecide}
            />
          ))}
        </section>
      )}
    </div>
  );
}

export default function AlertCentrePage() {
  return (
    <AdminGuard allow={["admin"]} portal="operations">
      <AlertCentreInner />
    </AdminGuard>
  );
}
