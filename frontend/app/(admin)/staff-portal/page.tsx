"use client";

/**
 * Staff hub — `/staff-portal`, the landing surface after unified staff login.
 *
 * Registry-driven mission control: tiles render from `lib/staff/registry.ts`
 * (the same source as every sidebar and the command palette, so hub and
 * chrome can never disagree). Layout:
 *   1. Time-aware greeting + the signed-in first name.
 *   2. A prominent search bar that opens the shell's command palette —
 *      one action to reach any page in any permitted portal.
 *   3. Portal tiles grouped by domain (Clinical / Operations / Business /
 *      Workforce), showing only what the role can open.
 *   4. A subdued "More portals" strip for locked tiles, so staff still
 *      discover what exists and who to ask for access.
 *
 * Access: any staff role (`AdminGuard portal="hub"`); per-portal locking
 * mirrors the registry `roles` lists. UX-level only — backend enforces.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Lock, Search } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { OPEN_PALETTE_EVENT } from "@/components/staff/shell/StaffShell";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import {
  ACCENTS, HUB_GROUPS, HUB_PORTAL_ORDER, STAFF_PORTALS, portalAllowed,
  type StaffPortalDef,
} from "@/lib/staff/registry";

/** Time-of-day greeting — resolved after mount so SSR and client agree. */
function useGreeting(): string {
  const { t } = useI18n();
  const [hour, setHour] = useState<number | null>(null);
  useEffect(() => setHour(new Date().getHours()), []);
  const g = t.staffShell.hub;
  if (hour === null) return t.staffPortal.title;
  if (hour < 5) return g.greetingNight;
  if (hour < 12) return g.greetingMorning;
  if (hour < 17) return g.greetingAfternoon;
  if (hour < 21) return g.greetingEvening;
  return g.greetingNight;
}

function PortalTile({ portal }: { portal: StaffPortalDef }) {
  const { t, isHindi } = useI18n();
  const a = ACCENTS[portal.accent];
  const Icon = portal.icon;
  return (
    <Link
      href={portal.homeHref}
      className={cn(
        "group flex h-full flex-col rounded-2xl border bg-card p-5 ring-1 ring-transparent",
        "transition-all duration-300 hover:shadow-lg hover:-translate-y-0.5",
        a.tileHover,
      )}
    >
      <div className="flex items-start justify-between">
        <span className={cn("flex h-11 w-11 items-center justify-center rounded-xl ring-1", a.tileIcon)}>
          <Icon className="h-5 w-5" aria-hidden />
        </span>
        <ArrowRight
          className={cn(
            "h-4 w-4 mt-1 opacity-0 -translate-x-1 transition-all duration-300",
            "group-hover:opacity-100 group-hover:translate-x-0",
            a.text,
          )}
          aria-hidden
        />
      </div>
      <h3 className={cn("mt-4 font-semibold", isHindi && "font-hindi")}>{portal.name(t)}</h3>
      <p className={cn("mt-1 text-xs leading-relaxed text-muted-foreground", isHindi && "font-hindi")}>
        {portal.description(t)}
      </p>
    </Link>
  );
}

function LockedTile({ portal }: { portal: StaffPortalDef }) {
  const { t, isHindi } = useI18n();
  const Icon = portal.icon;
  return (
    <div
      aria-disabled
      className="flex h-full items-center gap-3 rounded-xl border border-dashed bg-muted/30 p-3.5 opacity-70"
    >
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
        <Icon className="h-4 w-4" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className={cn("truncate text-sm font-medium", isHindi && "font-hindi")}>{portal.name(t)}</p>
      </div>
      <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-muted px-2 py-1 text-[10px] font-medium text-muted-foreground">
        <Lock className="h-3 w-3" aria-hidden />
        {t.staffPortal.locked}
      </span>
    </div>
  );
}

function StaffPortalInner() {
  const { t, isHindi } = useI18n();
  const role = useAppStore((s) => s.role);
  const displayName = useAppStore((s) => s.displayName);
  const greeting = useGreeting();

  const ordered = HUB_PORTAL_ORDER.map((id) => STAFF_PORTALS[id]);
  const unlocked = ordered.filter((p) => portalAllowed(p, role));
  const locked = ordered.filter((p) => !portalAllowed(p, role));

  return (
    <div className="max-w-6xl">
      {/* Greeting */}
      <div className="mb-6 sm:mb-8">
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
          {t.staffPortal.eyebrow}
        </p>
        <h1 className={cn("text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {greeting}
          {displayName ? `, ${displayName.split(" ")[0]}` : ""}.
        </h1>
        <p className={cn("text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl", isHindi && "font-hindi")}>
          {t.staffPortal.subtitle}
        </p>
      </div>

      {/* One action to reach any page — opens the shell's command palette. */}
      <button
        type="button"
        onClick={() => window.dispatchEvent(new Event(OPEN_PALETTE_EVENT))}
        aria-label={t.staffShell.searchLabel}
        className={cn(
          "mb-8 sm:mb-10 flex w-full max-w-xl items-center gap-3 rounded-2xl border bg-card px-4 py-3.5",
          "text-sm text-muted-foreground shadow-sm transition-all hover:shadow-md hover:border-primary/30",
        )}
      >
        <Search className="h-4 w-4 shrink-0 text-primary" aria-hidden />
        <span className={cn("flex-1 truncate text-left", isHindi && "font-hindi")}>
          {t.staffShell.hub.searchCta}
        </span>
        <kbd className="hidden sm:inline-flex items-center rounded border bg-muted px-1.5 py-0.5 text-[10px] font-medium">
          {t.staffShell.shortcutHint}
        </kbd>
      </button>

      {/* Portals you can open, grouped by domain */}
      <div className="space-y-8 sm:space-y-10">
        {HUB_GROUPS.map((group) => {
          const portals = unlocked.filter((p) => p.hubGroup === group);
          if (portals.length === 0) return null;
          return (
            <section key={group} aria-label={t.staffShell.hub.groups[group]}>
              <h2
                className={cn(
                  "mb-3 text-xs font-semibold tracking-[0.18em] uppercase text-muted-foreground",
                  isHindi && "font-hindi",
                )}
              >
                {t.staffShell.hub.groups[group]}
              </h2>
              <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-4">
                {portals.map((p) => (
                  <PortalTile key={p.id} portal={p} />
                ))}
              </div>
            </section>
          );
        })}

        {/* Locked portals — visible so staff know what exists and who to ask. */}
        {locked.length > 0 && (
          <section aria-label={t.staffShell.hub.lockedTitle}>
            <h2
              className={cn(
                "mb-1 text-xs font-semibold tracking-[0.18em] uppercase text-muted-foreground",
                isHindi && "font-hindi",
              )}
            >
              {t.staffShell.hub.lockedTitle}
            </h2>
            <p className={cn("mb-3 text-xs text-muted-foreground", isHindi && "font-hindi")}>
              {t.staffShell.hub.lockedHint}
            </p>
            <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
              {locked.map((p) => (
                <LockedTile key={p.id} portal={p} />
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

export default function StaffPortalPage() {
  return (
    <AdminGuard portal="hub">
      <StaffPortalInner />
    </AdminGuard>
  );
}
