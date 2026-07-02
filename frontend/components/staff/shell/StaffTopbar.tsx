"use client";

/**
 * StaffTopbar — the glass header of the unified staff shell.
 *
 * Identical position and order on every staff portal so the chrome is
 * learned once:
 *
 *   [☰] Portal › Page ……… [Search ⌘K] [clock] [भाषा] [context] [🔔] [profile ▾]
 *
 * Responsibilities:
 * - Mobile hamburger (opens the drawer) + breadcrumb resolved from the
 *   portal registry (longest matching nav href wins).
 * - The global search / command-palette trigger — a visible button (for
 *   staff who never learn shortcuts) that also advertises Ctrl+K.
 * - A live clock (hospitals run on wall time — med passes, token calls).
 * - LanguageToggle on every portal (was previously admin/lab-only).
 * - Optional portal-specific `contextSlot` (e.g. the front-desk hospital
 *   picker) and `bell` slot, then the consolidated profile dropdown last —
 *   per docs/portal-design-system.md §4–5, no standalone Sign Out.
 */

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronRight, Clock3, Menu, Search } from "lucide-react";

import { LanguageToggle } from "@/components/layout/LanguageToggle";
import { StaffUserMenu } from "@/components/layout/StaffUserMenu";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import { findBreadcrumbItem, type StaffPortalDef } from "@/lib/staff/registry";

/** Live wall clock — renders only after mount so SSR/CSR never disagree. */
function StaffClock() {
  const { t } = useI18n();
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    setNow(new Date());
    const id = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(id);
  }, []);

  if (!now) return null;
  return (
    <div
      aria-label={t.staffShell.clockLabel}
      className="hidden xl:flex items-center gap-1.5 text-xs font-semibold tabular-nums text-muted-foreground shrink-0"
    >
      <Clock3 className="h-3.5 w-3.5" aria-hidden />
      {now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: true })}
    </div>
  );
}

interface StaffTopbarProps {
  portal: StaffPortalDef;
  /** False for hub-level chrome — hides the hamburger, shows the brand. */
  hasNav: boolean;
  onOpenDrawer: () => void;
  onOpenPalette: () => void;
  bell?: ReactNode;
  contextSlot?: ReactNode;
}

export function StaffTopbar({
  portal, hasNav, onOpenDrawer, onOpenPalette, bell, contextSlot,
}: StaffTopbarProps) {
  const { t, isHindi } = useI18n();
  const pathname = usePathname();

  const crumbItem = hasNav ? findBreadcrumbItem(portal, pathname) : undefined;
  const portalName = portal.name(t);
  // Skip the duplicate crumb when the matched page IS the portal home.
  const pageCrumb = crumbItem && crumbItem.href !== portal.homeHref ? crumbItem.label(t) : null;

  return (
    <header
      className={cn(
        "sticky top-0 z-30 border-b bg-background/80 backdrop-blur-md print:hidden",
      )}
    >
      <div className="flex h-14 items-center gap-2 sm:gap-3 px-3 sm:px-6">
        {hasNav ? (
          <>
            <button
              type="button"
              onClick={onOpenDrawer}
              aria-label={t.staffShell.sidebar.openMenu}
              className="lg:hidden inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
            >
              <Menu className="h-5 w-5" aria-hidden />
            </button>
            <nav
              aria-label="Breadcrumb"
              className="flex min-w-0 flex-1 items-center gap-1.5 text-sm overflow-hidden"
            >
              <span
                className={cn(
                  "truncate",
                  pageCrumb ? "text-muted-foreground" : "font-semibold text-foreground",
                  isHindi && "font-hindi",
                )}
              >
                {portalName}
              </span>
              {pageCrumb && (
                <>
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
                  <span className={cn("truncate font-semibold text-foreground", isHindi && "font-hindi")}>
                    {pageCrumb}
                  </span>
                </>
              )}
            </nav>
          </>
        ) : (
          <Link href="/staff-portal" className="flex min-w-0 flex-1 items-center gap-2" aria-label={portalName}>
            <LogoMark size="sm" />
            <LogoText size="md" className="hidden sm:flex" />
          </Link>
        )}

        {/* Global search — the visible door into the command palette. */}
        <button
          type="button"
          onClick={onOpenPalette}
          aria-label={t.staffShell.searchLabel}
          className={cn(
            "hidden md:flex h-9 w-52 lg:w-64 shrink-0 items-center gap-2 rounded-full border px-3.5",
            "bg-muted/40 text-sm text-muted-foreground hover:bg-muted transition-colors",
          )}
        >
          <Search className="h-4 w-4 shrink-0" aria-hidden />
          <span className={cn("flex-1 truncate text-left", isHindi && "font-hindi")}>
            {t.staffShell.searchPlaceholder}
          </span>
          <kbd className="hidden lg:inline-flex items-center rounded border bg-background px-1.5 py-0.5 text-[10px] font-medium">
            {t.staffShell.shortcutHint}
          </kbd>
        </button>
        <button
          type="button"
          onClick={onOpenPalette}
          aria-label={t.staffShell.searchLabel}
          className="md:hidden inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
        >
          <Search className="h-4 w-4" aria-hidden />
        </button>

        <StaffClock />
        <LanguageToggle />
        {contextSlot}
        {bell}
        <StaffUserMenu
          accent={portal.accent}
          icon={portal.icon}
          portalHomeHref={portal.homeHref}
          portalHomeLabel={portalName}
          loginRedirect={portal.loginRedirect}
        />
      </div>
    </header>
  );
}
