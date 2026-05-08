"use client";

import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  TrendingUp, TrendingDown, Minus, AlertTriangle,
  CheckCircle, AlertCircle, RefreshCw, Radio,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { operationsApi, hospitalsApi, type OperationsMetric, type OperationsAlert, type DepartmentLoad } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { formatDateTime } from "@/lib/utils/format";

const REFETCH_MS = 30_000;

// ── Trend icon ────────────────────────────────────────────────────────────────
function TrendIcon({ trend }: { trend: OperationsMetric["trend"] }) {
  if (trend === "up") return <TrendingUp className="h-4 w-4 text-red-500" aria-label="trending up" />;
  if (trend === "down") return <TrendingDown className="h-4 w-4 text-green-600" aria-label="trending down" />;
  return <Minus className="h-4 w-4 text-muted-foreground" aria-label="stable" />;
}

// ── Alert level badge ─────────────────────────────────────────────────────────
function AlertLevelBadge({ level }: { level: OperationsMetric["alert_level"] }) {
  const { t } = useI18n();
  if (level === "ok") return <Badge variant="success" className="gap-1 text-xs"><CheckCircle className="h-3 w-3" />{t.operations.alertLevel.ok}</Badge>;
  if (level === "warn") return <Badge variant="warning" className="gap-1 text-xs"><AlertTriangle className="h-3 w-3" />{t.operations.alertLevel.warn}</Badge>;
  return <Badge variant="destructive" className="gap-1 text-xs animate-pulse"><AlertCircle className="h-3 w-3" />{t.operations.alertLevel.critical}</Badge>;
}

// ── Metric card ───────────────────────────────────────────────────────────────
function MetricCard({ metric }: { metric: OperationsMetric }) {
  const { t } = useI18n();
  const labelKey = metric.key as keyof typeof t.operations.metrics;
  const label = t.operations.metrics[labelKey] ?? metric.key;
  const isPercent = metric.unit === "%";
  const pct = isPercent && metric.value_total
    ? Math.round((metric.value_current / metric.value_total) * 100)
    : isPercent ? Math.round(metric.value_current) : null;

  const borderClass =
    metric.alert_level === "critical" ? "border-red-400 shadow-red-100 shadow-md" :
    metric.alert_level === "warn" ? "border-amber-400" : "";

  return (
    <Card className={cn("transition-all", borderClass)}>
      <CardContent className="p-5">
        <div className="flex items-start justify-between mb-3">
          <p className="text-sm text-muted-foreground font-medium">{label}</p>
          <div className="flex items-center gap-1.5">
            <TrendIcon trend={metric.trend} />
            <AlertLevelBadge level={metric.alert_level} />
          </div>
        </div>

        <div className="flex items-end gap-2">
          <span className="text-3xl font-bold tabular-nums">
            {isPercent && pct !== null
              ? `${pct}`
              : metric.value_current}
          </span>
          <span className="text-muted-foreground text-sm mb-1">{metric.unit}</span>
          {metric.value_total && (
            <span className="text-muted-foreground text-xs mb-1 ml-auto">
              / {metric.value_total}
            </span>
          )}
        </div>

        {pct !== null && (
          <div className="mt-3 h-2 rounded-full bg-muted overflow-hidden">
            <div
              className={cn(
                "h-full rounded-full transition-all duration-700",
                pct >= 90 ? "bg-red-500" :
                pct >= 75 ? "bg-amber-500" : "bg-green-500"
              )}
              style={{ width: `${Math.min(pct, 100)}%` }}
              role="progressbar"
              aria-valuenow={pct}
              aria-valuemin={0}
              aria-valuemax={100}
            />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ── Alert item ────────────────────────────────────────────────────────────────
function AlertItem({ alert }: { alert: OperationsAlert }) {
  const icon =
    alert.severity === "critical" ? <AlertCircle className="h-4 w-4 text-red-500 shrink-0 mt-0.5" /> :
    alert.severity === "warn" ? <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" /> :
    <CheckCircle className="h-4 w-4 text-green-500 shrink-0 mt-0.5" />;

  return (
    <div className={cn(
      "flex gap-3 p-3 rounded-lg border text-sm",
      alert.severity === "critical" ? "bg-red-50 border-red-200" :
      alert.severity === "warn" ? "bg-amber-50 border-amber-200" :
      "bg-muted/50 border-border"
    )}>
      {icon}
      <div className="min-w-0">
        <p className="font-medium leading-snug">{alert.message}</p>
        <p className="text-xs text-muted-foreground mt-0.5">
          {formatDateTime(alert.created_at)}
        </p>
      </div>
    </div>
  );
}

// ── Department load bar ───────────────────────────────────────────────────────
function DeptLoadBar({ dept }: { dept: DepartmentLoad }) {
  const pct = Math.min(dept.load_percent, 100);
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-sm">
        <span className="font-medium truncate">{dept.department_name}</span>
        <div className="flex items-center gap-3 text-xs text-muted-foreground shrink-0">
          <span>{dept.current_patients} pts</span>
          <span>{dept.average_wait_minutes}min wait</span>
          <span className={cn(
            "font-semibold",
            pct >= 90 ? "text-red-600" : pct >= 75 ? "text-amber-600" : "text-green-600"
          )}>
            {pct}%
          </span>
        </div>
      </div>
      <div className="h-2 rounded-full bg-muted overflow-hidden">
        <div
          className={cn(
            "h-full rounded-full transition-all duration-700",
            pct >= 90 ? "bg-red-500" : pct >= 75 ? "bg-amber-500" : "bg-primary"
          )}
          style={{ width: `${pct}%` }}
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
        />
      </div>
    </div>
  );
}

// ── Countdown ─────────────────────────────────────────────────────────────────
function RefreshCountdown({ refetchedAt }: { refetchedAt: number }) {
  const [secs, setSecs] = useState(REFETCH_MS / 1000);
  useEffect(() => {
    setSecs(REFETCH_MS / 1000);
    const id = setInterval(() => setSecs((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [refetchedAt]);
  return <span className="text-xs text-muted-foreground">Next refresh in {secs}s</span>;
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function OperationsDashboardPage() {
  const { t, isHindi } = useI18n();
  const [facilityId, setFacilityId] = useState<string>("");

  const { data: hospitals = [] } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  // Auto-select first hospital
  useEffect(() => {
    if (hospitals.length && !facilityId) setFacilityId(hospitals[0].id);
  }, [hospitals, facilityId]);

  const {
    data,
    isLoading,
    dataUpdatedAt,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["operations", facilityId],
    queryFn: () => operationsApi.metrics(facilityId),
    refetchInterval: REFETCH_MS,
    enabled: !!facilityId,
    staleTime: 0,
  });

  const metrics = data?.metrics ?? [];
  const alerts = data?.alerts ?? [];
  const deptLoads = data?.department_loads ?? [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className={cn("text-2xl font-bold", isHindi && "font-hindi")}>
            {t.operations.title}
          </h1>
          <p className={cn("text-muted-foreground text-sm mt-0.5", isHindi && "font-hindi")}>
            {t.operations.subtitle}
          </p>
        </div>

        <div className="flex items-center gap-3">
          {/* Live indicator */}
          <div className="flex items-center gap-1.5">
            <Radio className={cn("h-4 w-4", isFetching ? "text-amber-500 animate-pulse" : "text-green-500")} aria-hidden />
            <span className="text-xs font-medium text-muted-foreground">LIVE</span>
          </div>

          {/* Facility selector */}
          <Select value={facilityId} onValueChange={setFacilityId}>
            <SelectTrigger className="w-52" aria-label={t.operations.selectFacility}>
              <SelectValue placeholder={t.operations.selectFacility} />
            </SelectTrigger>
            <SelectContent>
              {hospitals.map((h) => (
                <SelectItem key={h.id} value={h.id}>
                  {h.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Button
            variant="outline"
            size="icon"
            onClick={() => refetch()}
            disabled={isFetching}
            aria-label="Refresh metrics"
          >
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </div>

      {/* Countdown */}
      {dataUpdatedAt > 0 && <RefreshCountdown refetchedAt={dataUpdatedAt} />}

      {/* Metric cards */}
      {isLoading ? (
        <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-32 rounded-xl" />)}
        </div>
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-3 gap-4" role="list" aria-label="Hospital metrics">
          {metrics.map((m) => (
            <div key={m.key} role="listitem">
              <MetricCard metric={m} />
            </div>
          ))}
        </div>
      )}

      {/* Bottom section: alerts + dept load */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* AI Alerts */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className={cn("text-base flex items-center gap-2", isHindi && "font-hindi")}>
              <AlertTriangle className="h-4 w-4 text-amber-500" aria-hidden />
              {t.operations.alerts}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {isLoading
              ? Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14 rounded-lg" />)
              : alerts.length === 0
              ? (
                <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
                  <CheckCircle className="h-4 w-4 text-green-500" aria-hidden />
                  {t.operations.noAlerts}
                </div>
              )
              : alerts
                  .sort((a, b) => {
                    const order = { critical: 0, warn: 1, ok: 2 };
                    return (order[a.severity] ?? 3) - (order[b.severity] ?? 3);
                  })
                  .map((alert) => <AlertItem key={alert.id} alert={alert} />)
            }
          </CardContent>
        </Card>

        {/* Department load */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className={cn("text-base", isHindi && "font-hindi")}>
              {t.operations.departmentLoad}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {isLoading
              ? Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-8 rounded" />)
              : deptLoads.length === 0
              ? <p className="text-sm text-muted-foreground">No department data</p>
              : deptLoads
                  .sort((a, b) => b.load_percent - a.load_percent)
                  .map((d) => <DeptLoadBar key={d.department_name} dept={d} />)
            }
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
