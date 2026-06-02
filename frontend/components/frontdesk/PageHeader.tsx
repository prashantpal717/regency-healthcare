"use client";

/**
 * Front Desk page header — shared across every /frontdesk/* page so the
 * eyebrow / title / subtitle proportions match the doctor + patient
 * portals (same type scale, same violet eyebrow). Optional `action` slot
 * renders right-aligned controls on wide screens.
 */

import type { ReactNode } from "react";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

export function FrontDeskPageHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
}) {
  const { t, isHindi } = useI18n();
  return (
    <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-violet-600 mb-2">
          {t.frontDesk.eyebrow}
        </p>
        <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {title}
        </h1>
        {subtitle && (
          <p className={cn("text-sm sm:text-base text-muted-foreground mt-2 max-w-2xl", isHindi && "font-hindi")}>
            {subtitle}
          </p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </header>
  );
}
