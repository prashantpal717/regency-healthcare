"use client";

/**
 * Shared primitives for the Operations Command Centre pages
 * (`/operations`, `/operations/alerts`, `/operations/flow`).
 *
 * Key responsibilities:
 * - One severity/threshold vocabulary (colors, badges) reused by every panel
 *   so green/amber/red always means the same thing across the portal.
 * - Header chrome shared by all three pages: facility tabs, LIVE badge,
 *   refresh countdown.
 * - Small utilities: animated counters, Indian-notation currency formatting.
 *
 * Notes:
 * - Status colors are reserved for state (ok/warn/critical) and never used
 *   as chart series colors — series use the analytics PALETTE.
 *
 * @module
 */

import { useEffect, useState } from "react";
import { TrendingUp, TrendingDown, Minus } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import type { DepartmentLoad, HospitalSummary, OperationsMetric } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Operations pages poll on the documented staff-portal interval (30s). */
export const OPS_REFETCH_MS = 30_000;

// ── Threshold + severity vocabulary ───────────────────────────────────────────

/** Load thresholds shared by every bar/tile: <70 ok · 70–84 warn · ≥85 hot. */
export function loadColor(pct: number): { text: string; bar: string } {
  if (pct >= 85) return { text: "text-red-600", bar: "bg-red-500" };
  if (pct >= 70) return { text: "text-amber-600", bar: "bg-amber-500" };
  return { text: "text-green-600", bar: "bg-green-500" };
}

export interface SeverityStyle {
  bg: string;
  border: string;
  dot: string;
  title: string;
  badge: string;
}

/** One palette per severity, used by alert cards, network tiles and chips. */
export const SEVERITY_STYLES: Record<"critical" | "warn" | "ok", SeverityStyle> = {
  critical: {
    bg: "bg-red-50/80", border: "border-red-200", dot: "bg-red-500",
    title: "text-red-700", badge: "bg-red-100 text-red-700",
  },
  warn: {
    bg: "bg-amber-50/80", border: "border-amber-200", dot: "bg-amber-500",
    title: "text-amber-700", badge: "bg-amber-100 text-amber-700",
  },
  ok: {
    bg: "bg-emerald-50/80", border: "border-emerald-200", dot: "bg-emerald-500",
    title: "text-emerald-700", badge: "bg-emerald-100 text-emerald-700",
  },
};

export function TrendBadge({ trend }: { trend: OperationsMetric["trend"] }) {
  if (trend === "up")   return <TrendingUp   className="h-4 w-4 text-red-500" aria-label="trending up" />;
  if (trend === "down") return <TrendingDown className="h-4 w-4 text-green-600" aria-label="trending down" />;
  return                      <Minus         className="h-4 w-4 text-muted-foreground" aria-label="stable" />;
}

// ── Utilities ─────────────────────────────────────────────────────────────────

/** Eases a number toward `target` for the KPI counters (cheap rAF tween). */
export function useAnimatedNumber(target: number, durationMs = 600): number {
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

/** Formats INR in Indian notation for leadership tiles: ₹48.2L · ₹1.2Cr. */
export function formatInr(amount: number): string {
  if (amount >= 1_00_00_000) return `₹${(amount / 1_00_00_000).toFixed(1)}Cr`;
  if (amount >= 1_00_000) return `₹${(amount / 1_00_000).toFixed(1)}L`;
  return `₹${amount.toLocaleString("en-IN")}`;
}

// ── Header chrome ─────────────────────────────────────────────────────────────

/** Segmented city switcher — one tab per facility, styled like a pill group. */
export function FacilityTabs({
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

/** Pulsing LIVE chip; the ping animates while a refetch is in flight. */
export function LiveBadge({ isFetching }: { isFetching: boolean }) {
  const { t } = useI18n();
  return (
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
  );
}

/** Counts down to the next 30s auto-refresh; resets on every refetch. */
export function RefreshCountdown({ refetchedAt }: { refetchedAt: number }) {
  const { t } = useI18n();
  const [secs, setSecs] = useState(OPS_REFETCH_MS / 1000);
  useEffect(() => {
    setSecs(OPS_REFETCH_MS / 1000);
    const id = setInterval(() => setSecs((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [refetchedAt]);
  return (
    <span className="text-xs text-muted-foreground tabular-nums">
      {t.operations.nextRefresh} {secs}s
    </span>
  );
}

// ── Department load row ───────────────────────────────────────────────────────

export function DeptLoadRow({ dept }: { dept: DepartmentLoad }) {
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
