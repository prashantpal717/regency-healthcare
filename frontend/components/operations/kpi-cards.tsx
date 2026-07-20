"use client";

/**
 * KPI card family for the Operations Command Centre home page.
 *
 * One specialised card per headline metric (bed occupancy donut, OPD queue,
 * ICU availability, surgeries progress) plus a generic fallback, dispatched
 * by `<MetricCard>` on the metric key. Moved out of `operations/page.tsx`
 * during the command-centre redesign to keep page files within size limits.
 *
 * @module
 */

import {
  Activity, Bed, HeartPulse, Stethoscope, Users,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import type { OperationsMetric } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { TrendBadge, loadColor, useAnimatedNumber } from "./shared";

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

const ICONS: Record<string, typeof Bed> = {
  bed_occupancy: Bed,
  opd_queue: Users,
  icu_availability: HeartPulse,
  surgeries_today: Stethoscope,
};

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

function BedOccupancyCard({ metric }: { metric: OperationsMetric }) {
  const total = metric.value_total ?? 0;
  const pct = total ? Math.round((metric.value_current / total) * 100) : 0;
  const animated = useAnimatedNumber(pct);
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
          loadColor(occupancyPct).bar)}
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

/** Dispatches the right specialised card for a metric key. */
export function MetricCard({ metric }: { metric: OperationsMetric }) {
  switch (metric.key) {
    case "bed_occupancy":    return <BedOccupancyCard metric={metric} />;
    case "opd_queue":        return <OpdQueueCard metric={metric} />;
    case "icu_availability": return <IcuAvailabilityCard metric={metric} />;
    case "surgeries_today":  return <SurgeriesCard metric={metric} />;
    default: {
      const rounded = Math.round(metric.value_current);
      return <KpiShell metric={metric}>
        <p className="text-3xl font-bold tabular-nums truncate" title={String(rounded)}>
          {rounded}{metric.unit === "%" ? "%" : ""}
        </p>
        {metric.sub_label && <p className="text-xs text-muted-foreground mt-1.5 truncate">{metric.sub_label}</p>}
      </KpiShell>;
    }
  }
}
