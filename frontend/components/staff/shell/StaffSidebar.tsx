"use client";

/**
 * StaffSidebar — the desktop navigation rail of the unified staff shell.
 *
 * A deep-slate rail (scoped `.dark` so semantic tokens and the brand
 * wordmark flip to their dark variants) shared by every staff portal.
 * Only the accent colour and the nav tree vary — both come from the
 * portal's entry in `lib/staff/registry.ts`.
 *
 * Responsibilities:
 * - Brand block (logo + portal eyebrow) with a soft accent glow behind it.
 * - Grouped navigation with uppercase section labels, an accent "current
 *   page" bar on the active item, and locked entries for unshipped modules.
 * - Collapsible to an icon-only rail (labels move into `title` tooltips);
 *   state is owned by `StaffShell` so the toggle survives navigation.
 * - Footer: hub link ("All portals") + the collapse toggle. Sign-out stays
 *   in the profile dropdown per docs/portal-design-system.md §5.
 *
 * @remarks Hidden below `lg` (the mobile drawer takes over) and when
 * printing, so clinical printouts carry no chrome.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutGrid, Lock, PanelLeftClose, PanelLeftOpen } from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import { ACCENTS, isActivePath, type StaffPortalDef } from "@/lib/staff/registry";

interface StaffSidebarProps {
  portal: StaffPortalDef;
  collapsed: boolean;
  onToggleCollapsed: () => void;
}

export function StaffSidebar({ portal, collapsed, onToggleCollapsed }: StaffSidebarProps) {
  const { t, isHindi } = useI18n();
  const pathname = usePathname();
  const a = ACCENTS[portal.accent];

  return (
    <aside
      aria-label={t.staffShell.sidebar.navigation}
      className={cn(
        "dark relative hidden lg:flex shrink-0 flex-col sticky top-0 h-screen print:hidden",
        "bg-slate-950 text-slate-100 border-r border-slate-800",
        "transition-[width] duration-200 motion-reduce:transition-none",
        collapsed ? "w-[4.75rem]" : "w-[17rem]",
      )}
    >
      {/* Ambient accent glow — the portal's wayfinding colour, felt not shouted. */}
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-x-0 top-0 h-44 bg-gradient-to-b to-transparent opacity-60",
          a.railGlow,
        )}
      />

      {/* Brand + portal identity */}
      <div className={cn("relative border-b border-white/10", collapsed ? "p-3" : "p-4")}>
        <Link
          href={portal.homeHref}
          className={cn("flex items-center gap-3", collapsed && "justify-center")}
          aria-label={portal.name(t)}
        >
          <LogoMark size="sm" />
          {!collapsed && (
            <div className="min-w-0">
              <LogoText size="md" tagline={false} />
              <p
                className={cn(
                  "text-[9px] font-semibold tracking-[0.18em] uppercase mt-1 truncate",
                  a.railEyebrow,
                  isHindi && "font-hindi",
                )}
              >
                {portal.name(t)}
              </p>
            </div>
          )}
        </Link>
      </div>

      {/* Grouped nav */}
      <nav className="relative flex-1 overflow-y-auto px-3 py-4 space-y-5 [scrollbar-width:thin]">
        {portal.nav.map((group, gi) => (
          <div key={gi}>
            {group.label && !collapsed && (
              <p
                className={cn(
                  "px-3 mb-1.5 text-[10px] font-semibold tracking-[0.18em] uppercase text-slate-500",
                  isHindi && "font-hindi",
                )}
              >
                {group.label(t)}
              </p>
            )}
            <div className="space-y-0.5">
              {group.items.map(({ href, icon: Icon, label, exact, ready }) => {
                const text = label(t);
                if (ready === false) {
                  return (
                    <div
                      key={href}
                      aria-disabled
                      title={t.staffShell.sidebar.comingSoon}
                      className={cn(
                        "flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium",
                        "text-slate-600 cursor-not-allowed",
                        collapsed && "justify-center px-0 py-2.5",
                      )}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden />
                      {!collapsed && (
                        <>
                          <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>{text}</span>
                          <Lock className="h-3 w-3 shrink-0" aria-hidden />
                        </>
                      )}
                    </div>
                  );
                }
                const active = isActivePath(pathname, href, exact);
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    title={collapsed ? text : undefined}
                    className={cn(
                      "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium transition-colors",
                      active
                        ? a.railActive
                        : "text-slate-400 hover:text-slate-100 hover:bg-white/5",
                      collapsed && "justify-center px-0 py-2.5",
                    )}
                  >
                    {active && (
                      <span
                        aria-hidden
                        className={cn(
                          "absolute left-0 top-1/2 -translate-y-1/2 h-5 w-1 rounded-r-full",
                          a.railIndicator,
                        )}
                      />
                    )}
                    <Icon className="h-4 w-4 shrink-0" aria-hidden />
                    {!collapsed && (
                      <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>{text}</span>
                    )}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* Footer — hub link + collapse toggle. No Sign Out here (lives in the profile menu). */}
      <div className="relative border-t border-white/10 p-3 space-y-0.5">
        <Link
          href="/staff-portal"
          title={collapsed ? t.staffShell.sidebar.allPortals : undefined}
          className={cn(
            "flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium",
            "text-slate-400 hover:text-slate-100 hover:bg-white/5 transition-colors",
            collapsed && "justify-center px-0 py-2.5",
          )}
        >
          <LayoutGrid className="h-4 w-4 shrink-0" aria-hidden />
          {!collapsed && (
            <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>
              {t.staffShell.sidebar.allPortals}
            </span>
          )}
        </Link>
        <button
          type="button"
          onClick={onToggleCollapsed}
          aria-label={collapsed ? t.staffShell.sidebar.expand : t.staffShell.sidebar.collapse}
          title={collapsed ? t.staffShell.sidebar.expand : undefined}
          className={cn(
            "w-full flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium",
            "text-slate-500 hover:text-slate-100 hover:bg-white/5 transition-colors",
            collapsed && "justify-center px-0 py-2.5",
          )}
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4 shrink-0" aria-hidden />
          ) : (
            <PanelLeftClose className="h-4 w-4 shrink-0" aria-hidden />
          )}
          {!collapsed && (
            <span className={cn("flex-1 truncate text-left", isHindi && "font-hindi")}>
              {t.staffShell.sidebar.collapse}
            </span>
          )}
        </button>
      </div>
    </aside>
  );
}
