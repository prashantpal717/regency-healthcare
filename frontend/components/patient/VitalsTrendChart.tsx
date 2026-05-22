"use client";

/**
 * Inline-SVG vitals trend chart.
 *
 * Renders four mini line charts in a grid (BP systolic, Heart Rate, Blood
 * Sugar, SpO₂). One <svg> per metric, no chart library — every chart is
 * the same pattern:
 *
 *   - X axis = time (oldest left → newest right)
 *   - Y axis = value, auto-scaled with a 10 % top/bottom padding
 *   - Polyline of values + dots at each reading
 *   - A faint band showing the typical "normal" range when defined
 *
 * Designed for the lower density of patient-recorded data (a few readings
 * per week). For ICU-grade telemetry, swap in a proper chart lib later.
 */

import { useMemo } from "react";
import { Activity, Heart, Droplets, Wind } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

interface VitalReading {
  recorded_at: string;
  bp_systolic: number | null;
  bp_diastolic: number | null;
  heart_rate: number | null;
  spo2: number | null;
  blood_sugar: number | null;
}

interface SeriesConfig {
  key: keyof Pick<VitalReading, "bp_systolic" | "heart_rate" | "blood_sugar" | "spo2">;
  /** i18n label key picked up at render time inside the component. */
  labelKey: "systolicBp" | "heartRate" | "bloodSugar" | "spo2";
  unit: string;
  icon: React.ElementType;
  /** Colour vocabulary: line / dot / tinted band */
  stroke: string;
  fill: string;
  /** Healthy band (inclusive) for reference shading. Optional. */
  band?: [number, number];
  /** Per-reading formatter for the latest-value label */
  format: (v: number) => string;
}

// Configs are language-agnostic — labels resolved per-render via i18n.
const SERIES: SeriesConfig[] = [
  {
    key: "bp_systolic",
    labelKey: "systolicBp",
    unit: "mmHg",
    icon: Activity,
    stroke: "#2563EB",
    fill: "rgb(37 99 235 / 0.15)",
    band: [90, 130],
    format: (v) => String(Math.round(v)),
  },
  {
    key: "heart_rate",
    labelKey: "heartRate",
    unit: "bpm",
    icon: Heart,
    stroke: "#E11D48",
    fill: "rgb(225 29 72 / 0.15)",
    band: [60, 100],
    format: (v) => String(Math.round(v)),
  },
  {
    key: "blood_sugar",
    labelKey: "bloodSugar",
    unit: "mg/dL",
    icon: Droplets,
    stroke: "#D97706",
    fill: "rgb(217 119 6 / 0.15)",
    band: [70, 140],
    format: (v) => String(Math.round(v)),
  },
  {
    key: "spo2",
    labelKey: "spo2",
    unit: "%",
    icon: Wind,
    stroke: "#0891B2",
    fill: "rgb(8 145 178 / 0.15)",
    band: [95, 100],
    format: (v) => String(Math.round(v)),
  },
];

interface VitalsTrendChartProps {
  vitals: VitalReading[];
  className?: string;
}

export function VitalsTrendChart({ vitals, className }: VitalsTrendChartProps) {
  const { t } = useI18n();
  // Sort oldest → newest so the polyline reads left-to-right chronologically.
  const sorted = useMemo(
    () => [...vitals].sort(
      (a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime(),
    ),
    [vitals],
  );

  return (
    <Card className={className}>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Activity className="h-4 w-4 text-blue-600" aria-hidden />
          {t.portal.trends.title}
          <span className="text-xs font-normal text-muted-foreground ml-1">
            · {t.portal.trends.lastN} {sorted.length} {sorted.length === 1 ? t.portal.trends.reading : t.portal.trends.readings}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid gap-4 sm:grid-cols-2">
          {SERIES.map((cfg) => (
            <Sparkline key={cfg.key} cfg={cfg} vitals={sorted} />
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

// ── One sparkline ──────────────────────────────────────────────────────────

function Sparkline({ cfg, vitals }: { cfg: SeriesConfig; vitals: VitalReading[] }) {
  const { t } = useI18n();
  const label = t.portal.trends[cfg.labelKey];

  // viewBox dimensions chosen so 1 unit ≈ 1 px at the rendered size.
  const W = 280;
  const H = 90;
  const PAD = 8;

  // Pull just the readings that have a value for this metric.
  const points = useMemo(() => {
    const filtered = vitals
      .map((v) => ({ at: v.recorded_at, value: v[cfg.key] }))
      .filter((p): p is { at: string; value: number } => p.value != null);
    return filtered;
  }, [vitals, cfg.key]);

  if (points.length === 0) {
    return (
      <div className="rounded-xl border bg-muted/30 p-4 flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm">
          <cfg.icon className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
          <span className="font-medium text-muted-foreground">{label}</span>
        </div>
        <span className="text-xs text-muted-foreground italic">{t.portal.trends.noReadings}</span>
      </div>
    );
  }

  // Y scale — auto-fit, plus the healthy band so it always sits visibly.
  const valuesForScale = points.map((p) => p.value);
  if (cfg.band) valuesForScale.push(cfg.band[0], cfg.band[1]);
  const minV = Math.min(...valuesForScale);
  const maxV = Math.max(...valuesForScale);
  const span = Math.max(maxV - minV, 1);
  const pad = span * 0.1;
  const lo = minV - pad;
  const hi = maxV + pad;
  const scaleY = (v: number) => H - PAD - ((v - lo) / (hi - lo)) * (H - 2 * PAD);

  // X scale — linear by index (we don't honour real time gaps; that would
  // require a proper time axis. Linear-by-index is fine for "recent trend").
  const scaleX = (i: number) =>
    points.length === 1 ? W / 2 : PAD + (i / (points.length - 1)) * (W - 2 * PAD);

  const polyline = points.map((p, i) => `${scaleX(i)},${scaleY(p.value)}`).join(" ");
  const area = `M ${PAD},${H - PAD} L ${polyline} L ${W - PAD},${H - PAD} Z`;

  const latest = points[points.length - 1].value;
  const prev = points.length > 1 ? points[points.length - 2].value : null;
  const trend = prev == null ? 0 : latest - prev;

  return (
    <div className="rounded-xl border bg-card p-3">
      <div className="flex items-center justify-between mb-1.5">
        <div className="flex items-center gap-1.5 text-xs">
          <cfg.icon className="h-3.5 w-3.5" style={{ color: cfg.stroke }} aria-hidden />
          <span className="font-semibold text-foreground">{label}</span>
        </div>
        <div className="flex items-baseline gap-1">
          <span className="text-base font-bold tabular-nums">{cfg.format(latest)}</span>
          <span className="text-[10px] text-muted-foreground">{cfg.unit}</span>
          {trend !== 0 && (
            <span
              className={cn(
                "ml-1 text-[10px] font-bold tabular-nums",
                trend > 0 ? "text-rose-600" : "text-emerald-600",
              )}
            >
              {trend > 0 ? "↑" : "↓"}{cfg.format(Math.abs(trend))}
            </span>
          )}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full h-[90px]"
        preserveAspectRatio="none"
        aria-label={`${label} trend chart`}
      >
        {/* Healthy-range band */}
        {cfg.band && (
          <rect
            x={0}
            y={Math.min(scaleY(cfg.band[1]), scaleY(cfg.band[0]))}
            width={W}
            height={Math.abs(scaleY(cfg.band[0]) - scaleY(cfg.band[1]))}
            fill={cfg.fill}
            opacity={0.5}
          />
        )}

        {/* Filled area under the line — only when 2+ points */}
        {points.length > 1 && (
          <path d={area} fill={cfg.fill} stroke="none" />
        )}

        {/* Line */}
        {points.length > 1 && (
          <polyline
            points={polyline}
            fill="none"
            stroke={cfg.stroke}
            strokeWidth={1.8}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        )}

        {/* Dots — last one slightly bigger for emphasis */}
        {points.map((p, i) => (
          <circle
            key={i}
            cx={scaleX(i)}
            cy={scaleY(p.value)}
            r={i === points.length - 1 ? 3.2 : 2}
            fill={cfg.stroke}
            stroke="white"
            strokeWidth={1}
          />
        ))}
      </svg>

      {cfg.band && (
        <p className="text-[10px] text-muted-foreground mt-1">
          {t.portal.trends.healthyRange}: {cfg.band[0]}–{cfg.band[1]} {cfg.unit}
        </p>
      )}
    </div>
  );
}
