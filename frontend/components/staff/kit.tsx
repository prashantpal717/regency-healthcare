"use client";

/**
 * Staff UI kit — page-level primitives shared by all staff portals.
 *
 * Complements the unified `StaffShell` chrome with the in-page vocabulary
 * from docs/portal-design-system.md (§6 page header, §7 KPI cards, §9
 * empty states) plus a severity-tiered `StatusPill` so every portal speaks
 * one status language (colour + text, never colour alone — WCAG 1.4.1).
 *
 * Adopt incrementally: new pages use these; existing pages keep their
 * markup until they are next touched.
 */

import type { ComponentType, ReactNode } from "react";
import type { LucideIcon } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import { ACCENTS, type StaffAccent } from "@/lib/staff/registry";

// ─── StaffPageHeader ─────────────────────────────────────────────────────────

/** Props for {@link StaffPageHeader}. */
interface StaffPageHeaderProps {
  /** Small uppercase kicker above the title, tinted with the portal accent. */
  eyebrow?: string;
  title: string;
  subtitle?: string;
  /** Right-aligned action slot (primary button, filters…). */
  actions?: ReactNode;
  accent?: StaffAccent;
  className?: string;
}

/**
 * Standard page header: eyebrow / title / subtitle left, actions right.
 * Wraps Hindi text in `font-hindi` automatically.
 */
export function StaffPageHeader({
  eyebrow, title, subtitle, actions, accent = "blue", className,
}: StaffPageHeaderProps) {
  const { isHindi } = useI18n();
  return (
    <div className={cn("mb-6 sm:mb-8 flex flex-wrap items-start justify-between gap-4", className)}>
      <div className="min-w-0">
        {eyebrow && (
          <p
            className={cn(
              "text-[11px] sm:text-xs font-bold tracking-[0.2em] uppercase mb-2",
              ACCENTS[accent].text,
              isHindi && "font-hindi",
            )}
          >
            {eyebrow}
          </p>
        )}
        <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {title}
        </h1>
        {subtitle && (
          <p
            className={cn(
              "text-sm sm:text-base text-muted-foreground mt-2 max-w-2xl",
              isHindi && "font-hindi",
            )}
          >
            {subtitle}
          </p>
        )}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

// ─── StatCard ────────────────────────────────────────────────────────────────

/** Props for {@link StatCard}. */
interface StatCardProps {
  label: string;
  value: ReactNode;
  icon: LucideIcon;
  accent?: StaffAccent;
  /** Render skeletons while the query loads. */
  loading?: boolean;
  /** Gradient "hero" treatment for the page's primary metric. */
  hero?: boolean;
  /** Small secondary line under the value (delta, unit, caption). */
  caption?: string;
  className?: string;
}

/**
 * KPI stat tile per design-system §7 — label on top, accent icon chip
 * top-right, `tabular-nums` value so columns of numbers align.
 */
export function StatCard({
  label, value, icon: Icon, accent = "blue", loading, hero, caption, className,
}: StatCardProps) {
  const a = ACCENTS[accent];
  return (
    <Card
      className={cn(
        "hover:shadow-md transition-shadow",
        hero && "bg-gradient-to-br from-primary/10 via-background to-background ring-1 ring-primary/20",
        className,
      )}
    >
      <CardContent className="p-5">
        <div className="flex items-center justify-between mb-3">
          <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
            {label}
          </p>
          <span className={cn("flex h-9 w-9 items-center justify-center rounded-lg ring-1", a.tileIcon)}>
            <Icon className="h-4 w-4" aria-hidden />
          </span>
        </div>
        {loading ? (
          <Skeleton className="h-9 w-16" />
        ) : (
          <p className="text-3xl font-bold tabular-nums">{value}</p>
        )}
        {caption && !loading && (
          <p className="text-xs text-muted-foreground mt-1">{caption}</p>
        )}
      </CardContent>
    </Card>
  );
}

// ─── StatusPill ──────────────────────────────────────────────────────────────

/**
 * Severity tiers. `critical` is reserved for act-now states — over-using it
 * recreates the alert fatigue this kit exists to prevent.
 */
export type StatusTone = "critical" | "warning" | "positive" | "info" | "neutral";

const TONES: Record<StatusTone, { pill: string; dot: string }> = {
  critical: { pill: "bg-rose-50 text-rose-700 ring-rose-600/20", dot: "bg-rose-500" },
  warning:  { pill: "bg-amber-50 text-amber-700 ring-amber-600/20", dot: "bg-amber-500" },
  positive: { pill: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", dot: "bg-emerald-500" },
  info:     { pill: "bg-blue-50 text-blue-700 ring-blue-600/20", dot: "bg-blue-500" },
  neutral:  { pill: "bg-slate-100 text-slate-600 ring-slate-500/20", dot: "bg-slate-400" },
};

/** Props for {@link StatusPill}. */
interface StatusPillProps {
  tone: StatusTone;
  children: ReactNode;
  className?: string;
}

/** One status vocabulary for every portal: tinted pill + dot + text. */
export function StatusPill({ tone, children, className }: StatusPillProps) {
  const s = TONES[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset",
        s.pill,
        className,
      )}
    >
      <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", s.dot)} />
      {children}
    </span>
  );
}

// ─── EmptyState ──────────────────────────────────────────────────────────────

/** Props for {@link EmptyState}. */
interface EmptyStateProps {
  icon?: ComponentType<{ className?: string }>;
  /** Keep the copy specific — "No samples awaiting validation", not "No data". */
  title: string;
  hint?: string;
  action?: ReactNode;
  className?: string;
}

/** Calm, specific empty state — never a bare "No data" wall. */
export function EmptyState({ icon: Icon, title, hint, action, className }: EmptyStateProps) {
  const { isHindi } = useI18n();
  return (
    <Card className={cn("border-dashed", className)}>
      <CardContent className="flex flex-col items-center justify-center gap-2 py-10 text-center">
        {Icon && (
          <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-muted text-muted-foreground">
            <Icon className="h-5 w-5" aria-hidden />
          </span>
        )}
        <p className={cn("text-sm font-medium", isHindi && "font-hindi")}>{title}</p>
        {hint && (
          <p className={cn("text-xs text-muted-foreground max-w-sm", isHindi && "font-hindi")}>
            {hint}
          </p>
        )}
        {action && <div className="mt-2">{action}</div>}
      </CardContent>
    </Card>
  );
}
