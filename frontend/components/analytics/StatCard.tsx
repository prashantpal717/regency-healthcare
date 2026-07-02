"use client";

/**
 * KPI stat card — the at-a-glance row that anchors the analytics dashboard.
 *
 * Shows a label, a large value, an optional delta pill (up/down vs. prior
 * period), an accent icon chip, and an optional sparkline. Built on the
 * shared `Card` so it inherits border/shadow tokens.
 */

import * as React from "react";
import { TrendingUp, TrendingDown } from "lucide-react";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { Sparkline } from "./charts";

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  accent = "#2563eb",
  delta,
  spark,
}: {
  label: string;
  value: string | number;
  hint?: string;
  icon: React.ElementType;
  accent?: string;
  delta?: number;
  spark?: number[];
}) {
  const up = (delta ?? 0) >= 0;
  return (
    <Card className="group relative overflow-hidden p-5 transition-shadow hover:shadow-md">
      {/* accent wash */}
      <div
        className="pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full opacity-[0.07] transition-opacity group-hover:opacity-[0.12]"
        style={{ backgroundColor: accent }}
      />
      <div className="flex items-start justify-between">
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
          <p className="text-[1.75rem] font-bold leading-none tracking-tight">{value}</p>
        </div>
        <span
          className="flex h-10 w-10 items-center justify-center rounded-xl"
          style={{ backgroundColor: `${accent}1a`, color: accent }}
        >
          <Icon className="h-5 w-5" aria-hidden />
        </span>
      </div>

      <div className="mt-3 flex items-end justify-between gap-3">
        <div className="flex items-center gap-2">
          {delta !== undefined && (
            <span
              className={cn(
                "inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[11px] font-semibold",
                up ? "bg-green-100 text-green-700" : "bg-red-100 text-red-700",
              )}
            >
              {up ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
              {up ? "+" : ""}
              {delta}%
            </span>
          )}
          {hint && <span className="text-[11px] text-muted-foreground">{hint}</span>}
        </div>
        {spark && spark.length > 1 && (
          <div className="w-24">
            <Sparkline data={spark} stroke={accent} height={28} />
          </div>
        )}
      </div>
    </Card>
  );
}
