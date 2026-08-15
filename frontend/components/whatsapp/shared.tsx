"use client";

/**
 * Shared presentational helpers for the WhatsApp Command Centre.
 *
 * Small, local, and deliberately not promoted to `components/ui` — these encode
 * WhatsApp-specific vocabulary (sentiment labels, Meta delivery states) that no
 * other portal shares.
 */

import * as React from "react";
import { AlertCircle, Loader2 } from "lucide-react";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

/** Section wrapper — title, optional subtitle, and a bordered body. */
export function Panel({
  title,
  subtitle,
  action,
  children,
  className,
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("p-5", className)}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold tracking-tight">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-muted-foreground">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </Card>
  );
}

export function PanelLoading({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
      {label}
    </div>
  );
}

export function PanelError({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-destructive">
      <AlertCircle className="h-4 w-4" aria-hidden />
      {label}
    </div>
  );
}

export function PanelEmpty({ label }: { label: string }) {
  return (
    <p className="py-12 text-center text-sm text-muted-foreground">{label}</p>
  );
}

/**
 * Sentiment chip.
 *
 * `frustrated` gets its own destructive treatment rather than sharing
 * `negative`'s: it is the label that should pull a human in, and giving the two
 * the same colour would bury the actionable one among the merely unhappy.
 */
export function SentimentBadge({ sentiment }: { sentiment: string | null }) {
  if (!sentiment) return <span className="text-muted-foreground">—</span>;
  const variant: BadgeProps["variant"] =
    sentiment === "positive"
      ? "success"
      : sentiment === "frustrated"
        ? "destructive"
        : sentiment === "negative"
          ? "warning"
          : "secondary";
  return (
    <Badge variant={variant} className="capitalize">
      {sentiment}
    </Badge>
  );
}

export function ResolutionBadge({ resolution }: { resolution: string | null }) {
  if (!resolution) return <span className="text-muted-foreground">—</span>;
  const variant: BadgeProps["variant"] =
    resolution === "resolved"
      ? "success"
      : resolution === "escalated"
        ? "warning"
        : resolution === "abandoned"
          ? "destructive"
          : "secondary";
  return (
    <Badge variant={variant} className="capitalize">
      {resolution}
    </Badge>
  );
}

/** Compact duration — "4m 12s" / "45s" / "—". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${seconds}s`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return s ? `${m}m ${s}s` : `${m}m`;
}

/** Short local date-time for table cells. */
export function formatDateTime(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale, {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatTime(iso: string, locale: string): string {
  return new Date(iso).toLocaleTimeString(locale, {
    hour: "2-digit",
    minute: "2-digit",
  });
}
