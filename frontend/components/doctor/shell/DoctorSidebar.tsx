/**
 * Doctor-portal sidebar — rendered by `DoctorShell`.
 *
 * Left-rail navigation for the entire `(doctor)` route group:
 * Dashboard / Today's Queue / Patients / IPD / Schedule.
 *
 * Active-route detection is prefix-based — `/doctor/queue` and
 * `/doctor/queue/anything` both highlight the Queue link. The sidebar
 * sticks to the viewport top (`sticky top-0`) and stays the full
 * viewport height so it remains in place while the main column scrolls.
 *
 * Hidden when printing (via `print:hidden`) so saved-as-PDF
 * prescriptions / discharge summaries don't carry the navigation chrome.
 */

"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, Users, ClipboardList, BedDouble, CalendarClock,
  ChevronRight, FileSignature, Timer,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/doctor/dashboard",     icon: LayoutDashboard, key: "dashboard"     as const },
  // Exact-match so the legacy board doesn't also highlight on /queue/today.
  { href: "/doctor/queue",         icon: ClipboardList,   key: "queue"         as const, exact: true },
  { href: "/doctor/queue/today",   icon: Timer,           key: "queueToday"    as const },
  { href: "/doctor/patients",      icon: Users,           key: "patients"      as const },
  { href: "/doctor/prescriptions", icon: FileSignature,   key: "prescriptions" as const },
  { href: "/doctor/ipd",           icon: BedDouble,       key: "ipd"           as const },
  { href: "/doctor/schedule",      icon: CalendarClock,   key: "schedule"      as const },
];

export function DoctorSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();

  return (
    <aside
      aria-label="Doctor portal navigation"
      className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden"
    >
      {/* Brand chip */}
      <div className="p-4 border-b">
        <div className="group flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <LogoText size="md" tagline={false} />
            <p className="text-[9px] text-muted-foreground tracking-wider uppercase mt-1">
              {t.doctor.eyebrow}
            </p>
          </div>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-3 space-y-0.5">
        {NAV.map(({ href, icon: Icon, key, exact }) => {
          const isActive = exact
            ? pathname === href
            : pathname === href || pathname.startsWith(href + "/");
          return (
            <Link
              key={key}
              href={href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "group flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors",
                isActive
                  ? "bg-emerald-500/10 text-emerald-700"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1">{t.doctor.nav[key]}</span>
              {isActive && (
                <ChevronRight className="h-3.5 w-3.5 text-emerald-600" aria-hidden />
              )}
            </Link>
          );
        })}
      </nav>

      {/* Hub link */}
      <div className="p-3 border-t">
        <Link
          href="/staff-portal"
          className="block text-center text-xs text-muted-foreground hover:text-primary transition-colors py-1"
        >
          ← Staff Portal
        </Link>
      </div>
    </aside>
  );
}
