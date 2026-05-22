"use client";

/**
 * Animated page header used at the top of every patient-portal route.
 *
 * Replaces the plain three-line "eyebrow / title / subtitle" pattern with a
 * lightweight mesh-gradient header carrying:
 *
 *   - Two soft blurred orbs drifting via `motion-safe:animate-blob`
 *   - A faint radial-masked dot grid for depth
 *   - The standard eyebrow → bold title → muted subtitle stack
 *   - An optional `actions` slot (CTA buttons, filters, etc.)
 *   - An optional `live` pin that shows a pulsing green dot indicating
 *     the underlying query is auto-refreshing (60 s polling everywhere)
 *
 * Visual vocabulary intentionally matches `/home`, `/specialties` etc. so a
 * patient who arrives via the public site doesn't see two different
 * design systems — they see the same brand, just signed-in.
 */

import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface PortalPageHeroProps {
  /** Eyebrow caption — usually "PATIENT PORTAL". */
  eyebrow?: string;
  /** Bold H1 title. */
  title: string;
  /** Optional muted-foreground subtitle below the title. */
  subtitle?: string;
  /** Optional right-side slot — usually a Button or stat chip. */
  actions?: ReactNode;
  /**
   * If true, shows a small "Live" pulse chip in the eyebrow row indicating
   * the page's queries auto-refresh (60 s polling). Surfaces the polling
   * behaviour to the user so they know data is fresh.
   */
  live?: boolean;
  className?: string;
}

export function PortalPageHero({
  eyebrow = "PATIENT PORTAL",
  title,
  subtitle,
  actions,
  live = false,
  className,
}: PortalPageHeroProps) {
  return (
    <section className={cn("relative overflow-hidden -mx-4 -mt-6 px-4 pt-6 pb-2 sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8 sm:-mt-8 sm:pt-8 sm:pb-4", className)}>
      {/* ─── Background ──────────────────────────────────────────── */}
      {/* Soft brand-blue base */}
      <div
        aria-hidden
        className="absolute inset-0 -z-10 bg-gradient-to-b from-blue-50/60 via-background to-background dark:from-blue-950/20"
      />
      {/* Two drifting blurred orbs — calm, healthcare-appropriate */}
      <div
        aria-hidden
        className="absolute -top-14 -left-10 h-56 w-56 rounded-full bg-blue-400/15 blur-3xl motion-safe:animate-blob"
      />
      <div
        aria-hidden
        className="absolute -top-10 right-0 h-48 w-48 rounded-full bg-cyan-300/15 blur-3xl motion-safe:animate-blob"
        style={{ animationDelay: "-7s" }}
      />
      {/* Faint dot grid for depth */}
      <div
        aria-hidden
        className="absolute inset-0 -z-10 opacity-[0.035] [background-image:radial-gradient(currentColor_1px,transparent_1px)] [background-size:24px_24px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)] text-foreground"
      />

      {/* ─── Foreground content ─────────────────────────────────── */}
      <div className="relative flex items-start justify-between gap-4 flex-wrap pb-6">
        <div className="min-w-0 flex-1 max-w-3xl">
          <div className="flex items-center gap-2 mb-1 animate-in fade-in slide-in-from-bottom-2 duration-500">
            <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-600/85">
              {eyebrow}
            </p>
            {live && (
              <span
                className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 text-emerald-700 text-[9px] font-bold tracking-wider uppercase px-1.5 py-0.5 ring-1 ring-emerald-500/20"
                title="Auto-refreshes every 60 seconds"
              >
                <span className="relative flex h-1.5 w-1.5">
                  <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-400 motion-safe:animate-ping opacity-75" />
                  <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-500" />
                </span>
                Live
              </span>
            )}
          </div>

          <h1
            className="text-2xl sm:text-3xl font-bold tracking-tight animate-in fade-in slide-in-from-bottom-3 duration-500"
            style={{ animationDelay: "60ms" }}
          >
            {title}
          </h1>

          {subtitle && (
            <p
              className="text-sm text-muted-foreground mt-1.5 animate-in fade-in slide-in-from-bottom-4 duration-500"
              style={{ animationDelay: "120ms" }}
            >
              {subtitle}
            </p>
          )}
        </div>

        {actions && (
          <div
            className="shrink-0 animate-in fade-in slide-in-from-bottom-3 duration-500"
            style={{ animationDelay: "120ms" }}
          >
            {actions}
          </div>
        )}
      </div>
    </section>
  );
}
