"use client";

/**
 * Employee Self-Service (ESS) portal shell (HR programme S0).
 *
 * Chrome for the entire `(employee)` route group — mirrors the Front Desk /
 * Lab shells so every staff surface shares one visual language:
 *   1. EmployeeGuard — redirects to /staff-login?portal=employee unless the
 *      caller is employee / hr_manager / payroll_admin / admin.
 *   2. A left sidebar (brand + nav) + a sticky header (breadcrumb +
 *      StaffUserMenu) + a mobile nav strip.
 *
 * S0 ships only the Dashboard. Future ESS modules (profile, attendance,
 * leave, payslips, licences, roster) appear in the nav as disabled items —
 * mirroring the hub's "locked" idiom — and light up as each phase ships.
 * TODO(prashant): flip `ready: true` per module as S1+ pages land.
 */

import type { ReactNode } from "react";
import { useMemo } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, UserCircle, CalendarClock, CalendarDays, Receipt,
  BadgeCheck, CalendarRange, ShieldCheck, ChevronRight, Users, Lock, Star, GraduationCap, Receipt, Landmark,
} from "lucide-react";

import { EmployeeGuard } from "@/components/layout/EmployeeGuard";
import { EmployeeNotificationBell } from "@/components/layout/EmployeeNotificationBell";
import { StaffUserMenu } from "@/components/layout/StaffUserMenu";
import { PageTransition } from "@/components/layout/PageTransition";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

type NavKey = "dashboard" | "profile" | "attendance" | "leave" | "payslips" | "licenses" | "roster" | "credentials" | "performance" | "training" | "reimbursements" | "loans";

const NAV: { href: string; icon: typeof LayoutDashboard; key: NavKey; exact?: boolean; ready: boolean }[] = [
  { href: "/employee",            icon: LayoutDashboard, key: "dashboard",   exact: true, ready: true },
  { href: "/employee/profile",    icon: UserCircle,      key: "profile",     ready: true },
  { href: "/employee/attendance", icon: CalendarClock,   key: "attendance",  ready: true },
  { href: "/employee/leave",      icon: CalendarDays,    key: "leave",       ready: true },
  { href: "/employee/payslips",   icon: Receipt,         key: "payslips",    ready: true },
  { href: "/employee/credentials", icon: ShieldCheck,    key: "credentials", ready: true },
  { href: "/employee/performance", icon: Star,           key: "performance", ready: true },
  { href: "/employee/training",   icon: GraduationCap,   key: "training",    ready: true },
  { href: "/employee/reimbursements", icon: Receipt,     key: "reimbursements", ready: true },
  { href: "/employee/loans",      icon: Landmark,        key: "loans",       ready: true },
  { href: "/employee/licenses",   icon: BadgeCheck,      key: "licenses",    ready: false },
  { href: "/employee/roster",     icon: CalendarRange,   key: "roster",      ready: false },
];

function isActivePath(pathname: string, href: string, exact?: boolean): boolean {
  return exact ? pathname === href : pathname === href || pathname.startsWith(href + "/");
}

// ── Sidebar (desktop) ────────────────────────────────────────────────
function EmployeeSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();

  return (
    <aside
      aria-label="Employee navigation"
      className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden"
    >
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <LogoText size="md" tagline={false} />
            <p className="text-[9px] text-blue-600 font-semibold tracking-wider uppercase mt-1">
              {t.employee.eyebrow}
            </p>
          </div>
        </div>
      </div>

      <nav className="flex-1 px-2 py-3 space-y-0.5">
        {NAV.map(({ href, icon: Icon, key, exact, ready }) => {
          const isActive = isActivePath(pathname, href, exact);
          const label = t.employee.nav[key];
          if (!ready) {
            return (
              <div
                key={key}
                aria-disabled
                title={t.employee.dashboard.statusPlanned}
                className="flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium text-muted-foreground/50 cursor-not-allowed"
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden />
                <span className="flex-1">{label}</span>
                <Lock className="h-3 w-3" aria-hidden />
              </div>
            );
          }
          return (
            <Link
              key={key}
              href={href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "group flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors",
                isActive
                  ? "bg-blue-500/10 text-blue-700"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1">{label}</span>
              {isActive && <ChevronRight className="h-3.5 w-3.5 text-blue-600" aria-hidden />}
            </Link>
          );
        })}
      </nav>

      <div className="p-3 border-t">
        <Link
          href="/staff-portal"
          className="block text-center text-xs text-muted-foreground hover:text-primary transition-colors py-1"
        >
          ← {t.employee.staffPortal}
        </Link>
      </div>
    </aside>
  );
}

// ── Header (breadcrumb + profile menu) ───────────────────────────────
function EmployeeHeader() {
  const { t } = useI18n();
  const pathname = usePathname();

  const breadcrumb = useMemo(() => {
    const out: { key: string; label: string }[] = [
      { key: "portal", label: t.employee.portal },
    ];
    const seg = pathname.split("/").filter(Boolean)[1]; // ["employee", <seg>]
    if (seg && seg in t.employee.nav) {
      out.push({ key: seg, label: t.employee.nav[seg as NavKey] });
    } else {
      out.push({ key: "dashboard", label: t.employee.nav.dashboard });
    }
    return out;
  }, [pathname, t]);

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm min-w-0 overflow-hidden">
        {breadcrumb.map((seg, i) => (
          <span key={seg.key} className="flex items-center gap-1.5 min-w-0">
            {i > 0 && <ChevronRight className="h-3.5 w-3.5 text-muted-foreground shrink-0" aria-hidden />}
            <span className={cn(
              "truncate",
              i === breadcrumb.length - 1 ? "font-semibold text-foreground" : "text-muted-foreground",
            )}>
              {seg.label}
            </span>
          </span>
        ))}
      </nav>

      <div className="flex items-center gap-2 shrink-0">
        <EmployeeNotificationBell />
        <StaffUserMenu
          accent="blue"
          icon={Users}
          portalHomeHref="/employee"
          portalHomeLabel={t.employee.portal}
          loginRedirect="/staff-login?portal=employee"
        />
      </div>
    </header>
  );
}

// ── Mobile nav strip (sidebar hidden < lg) ───────────────────────────
function EmployeeMobileNav() {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <nav
      aria-label="Employee navigation"
      className="lg:hidden flex gap-1.5 overflow-x-auto border-b bg-background px-3 py-2 print:hidden [-ms-overflow-style:none] [scrollbar-width:none]"
    >
      {NAV.filter((n) => n.ready).map(({ href, icon: Icon, key, exact }) => {
        const isActive = isActivePath(pathname, href, exact);
        return (
          <Link
            key={key}
            href={href}
            aria-current={isActive ? "page" : undefined}
            className={cn(
              "flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium transition-colors",
              isActive
                ? "bg-blue-500/10 text-blue-700"
                : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
            )}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
            {t.employee.nav[key]}
          </Link>
        );
      })}
    </nav>
  );
}

export default function EmployeeShellLayout({ children }: { children: ReactNode }) {
  return (
    <EmployeeGuard>
      <div className="min-h-screen flex w-full max-w-[100rem] mx-auto bg-background">
        <EmployeeSidebar />
        <div className="flex-1 flex flex-col min-w-0">
          <EmployeeHeader />
          <EmployeeMobileNav />
          <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
            <PageTransition>{children}</PageTransition>
          </main>
        </div>
      </div>
    </EmployeeGuard>
  );
}
