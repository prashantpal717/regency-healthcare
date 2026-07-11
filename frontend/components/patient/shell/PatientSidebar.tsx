"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, Activity, Pill, FileText, TestTube2,
  Calendar, Receipt, ChevronRight, PanelLeftClose, PanelLeftOpen,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { cn } from "@/lib/utils";

// ── Sidebar nav ─────────────────────────────────────────────────────────
// Profile + Notifications were removed from the sidebar in May 2026 — the
// header's user-chip dropdown owns Profile/Logout, and the bell icon next
// to the user chip owns Notifications. Keeping them out of the sidebar
// avoids duplicate entry points and aligns the patient portal with the
// staff portal's "dropdown + bell" header pattern.
const NAV = [
  { href: "/portal",               icon: LayoutDashboard, key: "dashboard",     exact: true },
  { href: "/portal/vitals",        icon: Activity,        key: "vitals"               },
  { href: "/portal/medications",   icon: Pill,            key: "medications"          },
  { href: "/portal/prescriptions", icon: FileText,        key: "prescriptions"        },
  { href: "/portal/reports",       icon: TestTube2,       key: "labReports"           },
  { href: "/portal/appointments",  icon: Calendar,        key: "appointments"         },
  { href: "/portal/billing",       icon: Receipt,         key: "billing"              },
] as const;

type NavKey = typeof NAV[number]["key"];

interface PatientSidebarProps {
  collapsed: boolean;
  onToggleCollapsed: () => void;
}

export function PatientSidebar({ collapsed, onToggleCollapsed }: PatientSidebarProps) {
  const { t } = useI18n();
  const pathname  = usePathname();

  return (
    <aside
      aria-label="Patient portal navigation"
      className={cn(
        "shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden",
        "transition-[width] duration-200 motion-reduce:transition-none",
        collapsed ? "w-[4.75rem]" : "w-64",
      )}
    >
      {/* Brand */}
      <div className={cn("border-b", collapsed ? "p-3" : "p-4")}>
        <div className={cn("group flex items-center gap-3", collapsed && "justify-center")}>
          <LogoMark size="sm" />
          {!collapsed && (
            <div className="min-w-0">
              <LogoText size="md" tagline={false} />
              <p className="text-[9px] text-muted-foreground tracking-wider uppercase mt-1">
                Patient Portal
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-3 space-y-0.5" aria-label="Portal navigation">
        {NAV.map((item) => {
          const { href, icon: Icon, key } = item;
          const isActive = ("exact" in item && item.exact) ? pathname === href : pathname.startsWith(href);
          const label = t.portal[key as NavKey];
          return (
            <Link
              key={href}
              href={href}
              // Explicit ``prefetch`` so dev builds preload chunks too —
              // Next.js defaults to lazy prefetch in development which
              // is what made portal navigation feel sluggish.
              prefetch
              aria-current={isActive ? "page" : undefined}
              title={collapsed ? label : undefined}
              className={cn(
                "group relative flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-all duration-200",
                isActive
                  // Active item: gradient background + bold blue, plus a
                  // left-edge bar that doubles as a focus marker.
                  ? "bg-gradient-to-r from-blue-500/15 to-blue-500/5 text-blue-700 shadow-sm shadow-blue-500/10"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground hover:translate-x-0.5",
                collapsed && "justify-center px-0 py-2.5 hover:translate-x-0",
              )}
            >
              {/* Left-edge active indicator */}
              {isActive && (
                <span
                  aria-hidden
                  className="absolute left-0 top-1/2 -translate-y-1/2 h-5 w-[3px] rounded-r-full bg-gradient-to-b from-blue-500 to-cyan-400"
                />
              )}
              <Icon className={cn(
                "h-4 w-4 shrink-0 transition-transform",
                isActive && "scale-110",
              )} aria-hidden />
              {!collapsed && <span className="flex-1">{label}</span>}
              {!collapsed && isActive && <ChevronRight className="h-3.5 w-3.5 text-blue-600" aria-hidden />}
            </Link>
          );
        })}
      </nav>

      {/* Patient info + logout intentionally removed — the header's user
          chip dropdown is now the single source of identity / sign-out
          for desktop. Mobile keeps a logout button inside the drawer
          (see PatientMobileNav) since the dropdown is harder to discover
          on a phone. */}

      {/* Footer — collapse/close toggle for the desktop rail. */}
      <div className="border-t p-2">
        <button
          type="button"
          onClick={onToggleCollapsed}
          aria-label={collapsed ? t.portal.sidebar.expand : t.portal.sidebar.collapse}
          title={collapsed ? t.portal.sidebar.expand : undefined}
          className={cn(
            "w-full flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium",
            "text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors",
            collapsed && "justify-center px-0 py-2.5",
          )}
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4 shrink-0" aria-hidden />
          ) : (
            <PanelLeftClose className="h-4 w-4 shrink-0" aria-hidden />
          )}
          {!collapsed && <span className="flex-1 text-left">{t.portal.sidebar.collapse}</span>}
        </button>
      </div>
    </aside>
  );
}
