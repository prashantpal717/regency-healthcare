"use client";

/**
 * Billing UI kit — healthcare-warm design language (Epic UX refresh).
 *
 * Soft teal/emerald palette, airy spacing, rounded cards, gentle shadows,
 * friendly tinted icons, and lightweight pure-SVG data viz (no chart lib).
 * Shared across every /billing/* screen so the portal feels like one
 * cohesive, premium product.
 */

import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/* ── Tones ─────────────────────────────────────────────────────────── */

export type Tone = "emerald" | "teal" | "sky" | "amber" | "rose" | "violet" | "slate";

const TONE_SOFT: Record<Tone, string> = {
  emerald: "bg-emerald-500/10 text-emerald-600",
  teal: "bg-teal-500/10 text-teal-600",
  sky: "bg-sky-500/10 text-sky-600",
  amber: "bg-amber-500/10 text-amber-600",
  rose: "bg-rose-500/10 text-rose-600",
  violet: "bg-violet-500/10 text-violet-600",
  slate: "bg-slate-500/10 text-slate-600",
};

const TONE_TEXT: Record<Tone, string> = {
  emerald: "text-emerald-600",
  teal: "text-teal-600",
  sky: "text-sky-600",
  amber: "text-amber-600",
  rose: "text-rose-600",
  violet: "text-violet-600",
  slate: "text-slate-600",
};

const TONE_STROKE: Record<Tone, string> = {
  emerald: "#059669",
  teal: "#0d9488",
  sky: "#0284c7",
  amber: "#d97706",
  rose: "#e11d48",
  violet: "#7c3aed",
  slate: "#475569",
};

export const toneText = (t: Tone) => TONE_TEXT[t];
export const toneStroke = (t: Tone) => TONE_STROKE[t];

/* ── Warm page header ──────────────────────────────────────────────── */

export function BillingHero({
  eyebrow = "BILLING & PAYMENTS",
  title,
  subtitle,
  icon: Icon,
  actions,
  live = false,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: string;
  icon?: React.ElementType;
  actions?: ReactNode;
  live?: boolean;
}) {
  return (
    <section className="relative overflow-hidden rounded-3xl border border-emerald-100/70 bg-gradient-to-br from-emerald-50/80 via-teal-50/50 to-background px-5 py-5 sm:px-7 sm:py-6 dark:from-emerald-950/20 dark:via-teal-950/10 dark:border-emerald-900/30">
      <div aria-hidden className="pointer-events-none absolute -right-10 -top-12 h-44 w-44 rounded-full bg-emerald-400/20 blur-3xl motion-safe:animate-blob" />
      <div aria-hidden className="pointer-events-none absolute -bottom-16 right-24 h-40 w-40 rounded-full bg-teal-400/15 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "3s" }} />
      <div className="relative flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          {Icon && (
            <span className="hidden sm:flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-white/70 ring-1 ring-emerald-200/70 shadow-sm dark:bg-white/5">
              <Icon className="h-6 w-6 text-emerald-600" aria-hidden />
            </span>
          )}
          <div className="min-w-0">
            <p className="flex items-center gap-2 text-[11px] font-bold tracking-[0.18em] text-emerald-600/90">
              {eyebrow}
              {live && (
                <span className="inline-flex items-center gap-1 text-emerald-600">
                  <span className="relative flex h-1.5 w-1.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500/70" /><span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-500" /></span>
                  LIVE
                </span>
              )}
            </p>
            <h1 className="mt-1 text-2xl font-bold tracking-tight text-foreground">{title}</h1>
            {subtitle && <p className="mt-1 text-sm text-muted-foreground max-w-xl">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
      </div>
    </section>
  );
}

/* ── KPI stat card ─────────────────────────────────────────────────── */

export function StatCard({
  icon: Icon,
  label,
  value,
  sub,
  tone = "emerald",
  emphasis = false,
  children,
}: {
  icon: React.ElementType;
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: Tone;
  emphasis?: boolean;
  children?: ReactNode;
}) {
  return (
    <div
      className={cn(
        "group rounded-2xl border bg-card p-4 shadow-sm transition-all duration-300 hover:-translate-y-0.5 hover:shadow-md",
        emphasis ? "border-emerald-200/80 ring-1 ring-emerald-100" : "border-border",
      )}
    >
      <div className="flex items-center gap-2.5">
        <span className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-xl", TONE_SOFT[tone])}>
          <Icon className="h-[18px] w-[18px]" aria-hidden />
        </span>
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
      </div>
      <p className="mt-2.5 text-2xl font-bold tracking-tight tabular-nums">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
      {children && <div className="mt-2">{children}</div>}
    </div>
  );
}

/* ── Section card (titled container) ───────────────────────────────── */

export function SectionCard({
  title,
  icon: Icon,
  right,
  children,
  className,
  bodyClassName,
}: {
  title?: ReactNode;
  icon?: React.ElementType;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={cn("rounded-2xl border border-border bg-card shadow-sm", className)}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-2 border-b border-border/70 px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            {Icon && <Icon className="h-4 w-4 text-muted-foreground" aria-hidden />}
            {title}
          </div>
          {right}
        </header>
      )}
      <div className={cn("p-4", bodyClassName)}>{children}</div>
    </section>
  );
}

/* ── Sparkline (SVG) ───────────────────────────────────────────────── */

export function Sparkline({
  values,
  tone = "emerald",
  height = 36,
  className,
}: {
  values: number[];
  tone?: Tone;
  height?: number;
  className?: string;
}) {
  const w = 120;
  const h = height;
  const pad = 3;
  if (!values.length) return <div style={{ height: h }} className={className} />;
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const span = max - min || 1;
  const stepX = values.length > 1 ? (w - pad * 2) / (values.length - 1) : 0;
  const pts = values.map((v, i) => {
    const x = pad + i * stepX;
    const y = h - pad - ((v - min) / span) * (h - pad * 2);
    return [x, y] as const;
  });
  const line = pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${pad},${h - pad} ${line} ${(pad + (values.length - 1) * stepX).toFixed(1)},${h - pad}`;
  const stroke = TONE_STROKE[tone];
  const last = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className={cn("w-full", className)} style={{ height: h }} aria-hidden>
      <polygon points={area} fill={stroke} opacity={0.1} />
      <polyline points={line} fill="none" stroke={stroke} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
      {last && <circle cx={last[0]} cy={last[1]} r={2.6} fill={stroke} />}
    </svg>
  );
}

/* ── Donut (SVG) ───────────────────────────────────────────────────── */

export function Donut({
  segments,
  size = 120,
  thickness = 14,
  center,
}: {
  segments: { value: number; tone: Tone }[];
  size?: number;
  thickness?: number;
  center?: ReactNode;
}) {
  const r = (size - thickness) / 2;
  const c = 2 * Math.PI * r;
  const total = segments.reduce((s, x) => s + Math.max(0, x.value), 0) || 1;
  let offset = 0;
  return (
    <div className="relative inline-flex items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="currentColor" strokeWidth={thickness} className="text-muted/40" />
        {segments.map((s, i) => {
          const frac = Math.max(0, s.value) / total;
          const dash = frac * c;
          const el = (
            <circle
              key={i}
              cx={size / 2}
              cy={size / 2}
              r={r}
              fill="none"
              stroke={TONE_STROKE[s.tone]}
              strokeWidth={thickness}
              strokeDasharray={`${dash} ${c - dash}`}
              strokeDashoffset={-offset}
              strokeLinecap="round"
            />
          );
          offset += dash;
          return el;
        })}
      </svg>
      {center && <div className="absolute inset-0 flex flex-col items-center justify-center text-center">{center}</div>}
    </div>
  );
}

/* ── Horizontal bar meter ──────────────────────────────────────────── */

export function BarMeter({
  value,
  max,
  tone = "emerald",
  label,
  right,
}: {
  value: number;
  max: number;
  tone?: Tone;
  label?: ReactNode;
  right?: ReactNode;
}) {
  const pct = max > 0 ? Math.min(100, Math.round((Math.max(0, value) / max) * 100)) : 0;
  return (
    <div>
      {(label || right) && (
        <div className="mb-1 flex items-center justify-between text-xs">
          <span className="text-muted-foreground">{label}</span>
          <span className="font-medium tabular-nums">{right}</span>
        </div>
      )}
      <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, backgroundColor: TONE_STROKE[tone] }} />
      </div>
    </div>
  );
}

/* ── Status pill ───────────────────────────────────────────────────── */

export function StatusPill({ tone = "slate", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold", TONE_SOFT[tone])}>
      {children}
    </span>
  );
}
