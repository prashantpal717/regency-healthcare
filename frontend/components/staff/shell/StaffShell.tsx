"use client";

/**
 * StaffShell — the one layout chrome for every staff portal.
 *
 * Replaces the five hand-cloned shells (Doctor, Employee, Front Desk, Lab,
 * Blood Bank) and the bare logo-bar of the `(admin)` group with a single
 * config-driven frame:
 *
 *   ┌─────────┬──────────────────────────────────────────────┐
 *   │ dark    │ StaffTopbar (breadcrumb · search · clock ·   │
 *   │ rail    │   language · context · bell · profile)       │
 *   │ (nav    ├──────────────────────────────────────────────┤
 *   │  from   │ <main> — PageTransition-wrapped content      │
 *   │  the    │                                              │
 *   │ registry│                                              │
 *   └─────────┴──────────────────────────────────────────────┘
 *
 * Everything portal-specific (accent, icon, nav tree, roles, home) comes
 * from `lib/staff/registry.ts` — pass a `portalId` and the chrome is done.
 *
 * Also owns cross-cutting behaviours:
 * - Ctrl/⌘+K toggles the command palette; Escape closes palette + drawer.
 * - Drawer/palette auto-close on route change.
 * - Sidebar collapse persists to localStorage (read post-mount so SSR and
 *   the first client render agree).
 *
 * Portals with an empty nav (the `hub` pseudo-portal) render topbar-only
 * chrome — used by /staff-portal and /staff/profile.
 *
 * @remarks Route guards are NOT part of the shell — each layout keeps its
 * own guard wrapping (`DoctorGuard`, `AdminGuard allow=…`, …) so access
 * semantics are untouched by the redesign.
 */

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";

import { PageTransition } from "@/components/layout/PageTransition";
import { STAFF_PORTALS, flattenNav, type StaffPortalId } from "@/lib/staff/registry";
import { StaffSidebar } from "./StaffSidebar";
import { StaffTopbar } from "./StaffTopbar";
import { StaffMobileDrawer } from "./StaffMobileDrawer";
import { CommandPalette } from "./CommandPalette";

const COLLAPSE_KEY = "rh-staff-sidebar-collapsed";

/** Window event that opens the command palette from anywhere in the shell. */
export const OPEN_PALETTE_EVENT = "rh:open-palette";

/** Props for {@link StaffShell}. */
interface StaffShellProps {
  /** Which registry entry drives the chrome (accent, nav, identity). */
  portalId: StaffPortalId;
  children: ReactNode;
  /** Portal-specific notification bell, rendered before the profile menu. */
  bell?: ReactNode;
  /** Portal-specific scope picker (e.g. front-desk hospital selector). */
  contextSlot?: ReactNode;
}

export function StaffShell({ portalId, children, bell, contextSlot }: StaffShellProps) {
  const portal = STAFF_PORTALS[portalId];
  const pathname = usePathname();

  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  // Rehydrate the collapse preference after mount (avoids SSR mismatch).
  useEffect(() => {
    setCollapsed(window.localStorage.getItem(COLLAPSE_KEY) === "1");
  }, []);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((c) => {
      window.localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1");
      return !c;
    });
  }, []);

  // Global shortcuts: Ctrl/⌘+K palette, Escape closes overlays.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
        setDrawerOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Pages inside the shell (e.g. the hub's search bar) can open the palette
  // without prop-drilling by dispatching this window event.
  useEffect(() => {
    const onOpen = () => setPaletteOpen(true);
    window.addEventListener(OPEN_PALETTE_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_PALETTE_EVENT, onOpen);
  }, []);

  // Navigation always dismisses transient chrome.
  useEffect(() => {
    setDrawerOpen(false);
    setPaletteOpen(false);
  }, [pathname]);

  const hasNav = flattenNav(portal).length > 0;

  return (
    <div className="min-h-screen flex w-full bg-background">
      {hasNav && (
        <StaffSidebar portal={portal} collapsed={collapsed} onToggleCollapsed={toggleCollapsed} />
      )}
      <div className="flex-1 flex flex-col min-w-0">
        <StaffTopbar
          portal={portal}
          hasNav={hasNav}
          onOpenDrawer={() => setDrawerOpen(true)}
          onOpenPalette={() => setPaletteOpen(true)}
          bell={bell}
          contextSlot={contextSlot}
        />
        <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
          {/* Content column stays readable on ultra-wide clinical monitors. */}
          <div className="mx-auto w-full max-w-[90rem]">
            <PageTransition>{children}</PageTransition>
          </div>
        </main>
      </div>
      {hasNav && (
        <StaffMobileDrawer portal={portal} open={drawerOpen} onClose={() => setDrawerOpen(false)} />
      )}
      <CommandPalette portal={portal} open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
