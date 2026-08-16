"use client";

/**
 * Lightweight, dependency-free chart primitives for the analytics suite.
 *
 * The repo ships no charting library, so these are hand-built SVG/CSS
 * components: small, theme-aware (they read brand HSL tokens), accessible
 * (titles + roles), and animated with cheap CSS transitions. They cover the
 * dashboard's needs — KPI sparklines, categorical bars, a donut for splits,
 * and a smooth area trend — without adding bundle weight.
 */

import * as React from "react";
import { cn } from "@/lib/utils";

/** Shared series palette — chosen for contrast in both light and dark mode. */
export const PALETTE = [
  "#2563eb", // blue (brand)
  "#0d9488", // teal
  "#f59e0b", // amber
  "#8b5cf6", // violet
  "#ef4444", // red
  "#06b6d4", // cyan
  "#ec4899", // pink
  "#10b981", // emerald
  "#6366f1", // indigo
  "#f97316", // orange
];

interface Datum {
  label: string;
  value: number;
}

// ── Sparkline ─────────────────────────────────────────────────────────────────
export function Sparkline({
  data,
  stroke = "#2563eb",
  className,
  height = 36,
}: {
  data: number[];
  stroke?: string;
  className?: string;
  height?: number;
}) {
  const w = 120;
  const max = Math.max(...data, 1);
  const min = Math.min(...data, 0);
  const span = max - min || 1;
  const pts = data.map((v, i) => {
    const x = (i / (data.length - 1 || 1)) * w;
    const y = height - ((v - min) / span) * (height - 4) - 2;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const area = `0,${height} ${pts.join(" ")} ${w},${height}`;
  const id = React.useId();
  return (
    <svg
      viewBox={`0 0 ${w} ${height}`}
      preserveAspectRatio="none"
      className={cn("w-full", className)}
      style={{ height }}
      aria-hidden
    >
      <defs>
        <linearGradient id={`spark-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={stroke} stopOpacity="0.25" />
          <stop offset="100%" stopColor={stroke} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={area} fill={`url(#spark-${id})`} />
      <polyline
        points={pts.join(" ")}
        fill="none"
        stroke={stroke}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

// ── Horizontal / vertical bar chart ───────────────────────────────────────────
export function BarChart({
  data,
  color = "#2563eb",
  multicolor = false,
  className,
}: {
  data: Datum[];
  color?: string;
  multicolor?: boolean;
  className?: string;
}) {
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <div className={cn("space-y-3", className)}>
      {data.map((d, i) => (
        <div key={d.label} className="grid grid-cols-[7.5rem_1fr_2.5rem] items-center gap-3">
          <span className="truncate text-xs font-medium text-muted-foreground" title={d.label}>
            {d.label}
          </span>
          <div className="h-2.5 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full transition-all duration-700 ease-out"
              style={{
                width: `${(d.value / max) * 100}%`,
                backgroundColor: multicolor ? PALETTE[i % PALETTE.length] : color,
              }}
            />
          </div>
          <span className="text-right text-xs font-semibold tabular-nums">{d.value}</span>
        </div>
      ))}
    </div>
  );
}

// ── Donut chart ───────────────────────────────────────────────────────────────
export function DonutChart({
  data,
  size = 168,
  thickness = 22,
  centerValue,
  centerLabel,
}: {
  data: Datum[];
  size?: number;
  thickness?: number;
  centerValue?: string | number;
  centerLabel?: string;
}) {
  const total = data.reduce((s, d) => s + d.value, 0) || 1;
  const r = (size - thickness) / 2;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="flex items-center gap-5">
      <svg width={size} height={size} className="-rotate-90" role="img" aria-label="distribution">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={thickness} className="stroke-muted" />
        {data.map((d, i) => {
          const len = (d.value / total) * c;
          const seg = (
            <circle
              key={d.label}
              cx={size / 2}
              cy={size / 2}
              r={r}
              fill="none"
              stroke={PALETTE[i % PALETTE.length]}
              strokeWidth={thickness}
              strokeDasharray={`${len} ${c - len}`}
              strokeDashoffset={-offset}
              strokeLinecap="butt"
              style={{ transition: "stroke-dasharray 0.7s ease-out" }}
            >
              <title>{`${d.label}: ${d.value}`}</title>
            </circle>
          );
          offset += len;
          return seg;
        })}
      </svg>
      <div className="flex-1 space-y-2">
        {(centerValue !== undefined || centerLabel) && (
          <div className="mb-3">
            <p className="text-2xl font-bold tracking-tight">{centerValue}</p>
            <p className="text-xs text-muted-foreground">{centerLabel}</p>
          </div>
        )}
        {data.map((d, i) => (
          <div key={d.label} className="flex items-center gap-2 text-sm">
            <span
              className="h-2.5 w-2.5 shrink-0 rounded-sm"
              style={{ backgroundColor: PALETTE[i % PALETTE.length] }}
            />
            <span className="flex-1 text-muted-foreground">{d.label}</span>
            <span className="font-semibold tabular-nums">{d.value}</span>
            <span className="w-10 text-right text-xs text-muted-foreground tabular-nums">
              {Math.round((d.value / total) * 100)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Area / line trend chart ───────────────────────────────────────────────────
export function AreaChart({
  data,
  color = "#2563eb",
  height = 200,
}: {
  data: Datum[];
  color?: string;
  height?: number;
}) {
  const w = 600;
  const padX = 8;
  const padTop = 16;
  const padBottom = 26;
  const innerH = height - padTop - padBottom;
  const max = Math.max(...data.map((d) => d.value), 1);
  const stepX = (w - padX * 2) / (data.length - 1 || 1);
  const x = (i: number) => padX + i * stepX;
  const y = (v: number) => padTop + innerH - (v / max) * innerH;
  const line = data.map((d, i) => `${x(i).toFixed(1)},${y(d.value).toFixed(1)}`).join(" ");
  const area = `${padX},${padTop + innerH} ${line} ${w - padX},${padTop + innerH}`;
  const id = React.useId();
  return (
    <svg viewBox={`0 0 ${w} ${height}`} className="w-full" style={{ height }} role="img" aria-label="trend">
      <defs>
        <linearGradient id={`area-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.22" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      {/* gridlines */}
      {[0.25, 0.5, 0.75, 1].map((g) => (
        <line
          key={g}
          x1={padX}
          x2={w - padX}
          y1={padTop + innerH - g * innerH}
          y2={padTop + innerH - g * innerH}
          className="stroke-border"
          strokeWidth="1"
          strokeDasharray="3 4"
          opacity="0.6"
        />
      ))}
      <polygon points={area} fill={`url(#area-${id})`} />
      <polyline
        points={line}
        fill="none"
        stroke={color}
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {data.map((d, i) => (
        <g key={d.label}>
          <circle cx={x(i)} cy={y(d.value)} r="3.5" fill={color} stroke="hsl(var(--card))" strokeWidth="2">
            <title>{`${d.label}: ${d.value}`}</title>
          </circle>
          <text
            x={x(i)}
            y={height - 8}
            textAnchor="middle"
            className="fill-muted-foreground text-[10px]"
          >
            {d.label}
          </text>
        </g>
      ))}
    </svg>
  );
}

// ── Heatmap ───────────────────────────────────────────────────────────────────
/**
 * Weekday × hour grid, coloured by intensity.
 *
 * The one primitive the analytics suite was missing. Built as a CSS grid rather
 * than SVG because every cell needs its own tooltip and the layout is a plain
 * matrix — SVG would buy nothing and cost accessibility.
 *
 * `mode` picks the colour ramp:
 *   • `"intensity"` — single-hue ramp by relative volume (how busy).
 *   • `"sentiment"` — diverging red→neutral→green ramp over a −1…+1 score,
 *     so a bad hour reads as red at a glance instead of merely "dark".
 *
 * Cells with no data render as muted rather than as the ramp's zero colour: an
 * hour with no conversations is *absent*, not neutral-sentiment, and colouring
 * it like a real reading would invent data that was never observed.
 */
export interface HeatCell {
  weekday: number; // 0 = Monday
  hour: number;
  count: number;
  value?: number; // −1…+1 when mode = "sentiment"
}

export function Heatmap({
  data,
  mode = "intensity",
  weekdayLabels,
  className,
}: {
  data: HeatCell[];
  mode?: "intensity" | "sentiment";
  weekdayLabels: string[];
  className?: string;
}) {
  const byKey = new Map(data.map((d) => [`${d.weekday}-${d.hour}`, d]));
  const max = Math.max(1, ...data.map((d) => d.count));

  const colorFor = (cell?: HeatCell): string => {
    if (!cell || cell.count === 0) return "hsl(var(--muted))";
    if (mode === "sentiment") {
      const v = cell.value ?? 0;
      // Diverging ramp: red (−1) → amber (0) → emerald (+1).
      const hue = v <= 0 ? 0 + (v + 1) * 38 : 38 + v * 122;
      const alpha = 0.25 + 0.6 * (cell.count / max);
      return `hsla(${hue}, 72%, 45%, ${alpha})`;
    }
    return `hsla(217, 91%, 55%, ${0.12 + 0.88 * (cell.count / max)})`;
  };

  return (
    <div className={cn("overflow-x-auto", className)}>
      <div className="min-w-[640px]">
        {/* Hour axis — every 3rd hour labelled so the row stays readable. */}
        <div className="mb-1 grid grid-cols-[2.5rem_repeat(24,1fr)] gap-px">
          <span />
          {Array.from({ length: 24 }, (_, h) => (
            <span key={h} className="text-center text-[9px] text-muted-foreground tabular-nums">
              {h % 3 === 0 ? h : ""}
            </span>
          ))}
        </div>

        {weekdayLabels.map((label, wd) => (
          <div key={label} className="grid grid-cols-[2.5rem_repeat(24,1fr)] gap-px">
            <span className="flex items-center pr-1 text-[10px] font-medium text-muted-foreground">
              {label}
            </span>
            {Array.from({ length: 24 }, (_, h) => {
              const cell = byKey.get(`${wd}-${h}`);
              return (
                <div
                  key={h}
                  className="aspect-square rounded-[2px] transition-colors"
                  style={{ backgroundColor: colorFor(cell) }}
                  title={
                    cell && cell.count
                      ? `${label} ${String(h).padStart(2, "0")}:00 — ${cell.count}` +
                        (mode === "sentiment" ? ` · ${(cell.value ?? 0).toFixed(2)}` : "")
                      : `${label} ${String(h).padStart(2, "0")}:00 — 0`
                  }
                />
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Funnel ────────────────────────────────────────────────────────────────────
/**
 * Horizontal funnel with per-step conversion and drop-off.
 *
 * Bar width is each step's share of the *entry cohort*, so the visual shape is
 * the conversion story — the panel exists to make the biggest drop obvious
 * without reading any numbers.
 */
export function FunnelChart({
  steps,
  dropOffLabel,
}: {
  steps: { label: string; count: number; conversion: number; drop_off: number }[];
  dropOffLabel: string;
}) {
  return (
    <div className="space-y-2">
      {steps.map((s, i) => (
        <div key={s.label} className="space-y-1">
          <div className="flex items-baseline justify-between text-sm">
            <span className="font-medium">{s.label}</span>
            <span className="tabular-nums text-muted-foreground">
              {s.count} · {s.conversion}%
            </span>
          </div>
          <div className="h-7 w-full overflow-hidden rounded-md bg-muted">
            <div
              className="h-full rounded-md transition-[width] duration-700 ease-out"
              style={{
                width: `${Math.max(2, s.conversion)}%`,
                backgroundColor: PALETTE[i % PALETTE.length],
              }}
            />
          </div>
          {i > 0 && s.drop_off > 0 && (
            <p className="text-[11px] text-muted-foreground">
              −{s.drop_off}% {dropOffLabel}
            </p>
          )}
        </div>
      ))}
    </div>
  );
}
