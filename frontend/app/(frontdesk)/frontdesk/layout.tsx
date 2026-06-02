"use client";

/**
 * Front Desk portal shell layout (M19.10).
 *
 * Chrome for the entire `(frontdesk)` route group — mirrors the doctor
 * portal's shell (`DoctorShell`) so reception, clinical, and patient
 * surfaces share one visual language:
 *   1. FrontDeskGuard — redirects to /staff-login?portal=frontdesk unless
 *      authorised (front_desk / admin).
 *   2. FrontDeskHospitalProvider — single-hospital scope for all queries.
 *   3. A left sidebar (brand + nav), a sticky header (breadcrumb +
 *      hospital picker + user chip + sign-out), and a mobile nav strip.
 */

import type { ReactNode } from "react";
import { useMemo } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  LayoutDashboard, UserSearch, CalendarPlus, CheckSquare, Receipt, Search,
  LogOut, ChevronRight, Building2, ConciergeBell,
} from "lucide-react";

import { FrontDeskGuard } from "@/components/layout/FrontDeskGuard";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  FrontDeskHospitalProvider, useFrontDeskHospital,
} from "@/lib/frontdesk/hospital-context";

const NAV = [
  { href: "/frontdesk",          icon: LayoutDashboard, key: "dashboard" as const, exact: true },
  { href: "/frontdesk/patients", icon: UserSearch,      key: "patients" as const },
  { href: "/frontdesk/book",     icon: CalendarPlus,    key: "book" as const },
  { href: "/frontdesk/checkin",  icon: CheckSquare,     key: "checkin" as const },
  { href: "/frontdesk/billing",  icon: Receipt,         key: "billing" as const },
  { href: "/frontdesk/enquiry",  icon: Search,          key: "enquiry" as const },
];

function isActivePath(pathname: string, href: string, exact?: boolean): boolean {
  return exact ? pathname === href : pathname === href || pathname.startsWith(href + "/");
}

// ── Sidebar (desktop) ────────────────────────────────────────────────
function FrontDeskSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();

  return (
    <aside
      aria-label="Front desk navigation"
      className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden"
    >
      {/* Brand chip */}
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <LogoText size="md" tagline={false} />
            <p className="text-[9px] text-violet-600 font-semibold tracking-wider uppercase mt-1">
              {t.frontDesk.eyebrow}
            </p>
          </div>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-3 space-y-0.5">
        {NAV.map(({ href, icon: Icon, key, exact }) => {
          const isActive = isActivePath(pathname, href, exact);
          return (
            <Link
              key={key}
              href={href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "group flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors",
                isActive
                  ? "bg-violet-500/10 text-violet-700"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1">{t.frontDesk.nav[key]}</span>
              {isActive && <ChevronRight className="h-3.5 w-3.5 text-violet-600" aria-hidden />}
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
          ← {t.frontDesk.staffPortal}
        </Link>
      </div>
    </aside>
  );
}

// ── Hospital picker (header pill) ────────────────────────────────────
function HospitalSelector() {
  const { t } = useI18n();
  const { hospitals, hospitalId, setHospitalId } = useFrontDeskHospital();
  if (hospitals.length === 0) return null;
  return (
    <div className="flex items-center gap-1.5 rounded-full border border-violet-500/20 bg-violet-500/5 pl-3 pr-1 py-1">
      <Building2 className="h-3.5 w-3.5 text-violet-600 shrink-0" aria-hidden />
      <select
        aria-label={t.frontDesk.hospital}
        value={hospitalId ?? ""}
        onChange={(e) => setHospitalId(e.target.value)}
        className="bg-transparent text-xs font-medium text-foreground focus:outline-none cursor-pointer max-w-[10rem] truncate"
      >
        {hospitals.map((h) => (
          <option key={h.id} value={h.id}>{h.name}</option>
        ))}
      </select>
    </div>
  );
}

// ── Header (breadcrumb + actions) ────────────────────────────────────
function FrontDeskHeader() {
  const { t } = useI18n();
  const router = useRouter();
  const pathname = usePathname();
  const clearAuth = useAppStore((s) => s.clearAuth);
  const displayName = useAppStore((s) => s.displayName);
  const username = useAppStore((s) => s.username);

  const breadcrumb = useMemo(() => {
    const out: { key: string; label: string }[] = [
      { key: "portal", label: t.frontDesk.portal },
    ];
    const seg = pathname.split("/").filter(Boolean)[1]; // ["frontdesk", <seg>]
    if (seg && seg in t.frontDesk.nav) {
      out.push({ key: seg, label: t.frontDesk.nav[seg as keyof typeof t.frontDesk.nav] });
    } else {
      out.push({ key: "dashboard", label: t.frontDesk.nav.dashboard });
    }
    return out;
  }, [pathname, t]);

  function handleSignOut() {
    clearAuth();
    router.replace("/staff-login?portal=frontdesk");
  }

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden">
      {/* Breadcrumb */}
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

      {/* Right actions */}
      <div className="flex items-center gap-2 shrink-0">
        <HospitalSelector />

        {(displayName || username) && (
          <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full bg-violet-500/5 border border-violet-500/15">
            <div className="h-6 w-6 rounded-full bg-violet-500/15 flex items-center justify-center">
              <ConciergeBell className="h-3.5 w-3.5 text-violet-600" aria-hidden />
            </div>
            <div className="flex flex-col leading-tight">
              <span className="text-xs font-semibold text-foreground">{displayName ?? username}</span>
              <span className="text-[10px] text-muted-foreground">{t.frontDesk.greeting}</span>
            </div>
          </div>
        )}

        <Button
          variant="ghost"
          size="sm"
          onClick={handleSignOut}
          className="text-muted-foreground hover:text-destructive"
        >
          <LogOut className="h-4 w-4 mr-1.5" aria-hidden />
          {t.frontDesk.signOut}
        </Button>
      </div>
    </header>
  );
}

// ── Mobile nav strip (sidebar is hidden < lg) ────────────────────────
function FrontDeskMobileNav() {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <nav
      aria-label="Front desk navigation"
      className="lg:hidden flex gap-1.5 overflow-x-auto border-b bg-background px-3 py-2 print:hidden [-ms-overflow-style:none] [scrollbar-width:none]"
    >
      {NAV.map(({ href, icon: Icon, key, exact }) => {
        const isActive = isActivePath(pathname, href, exact);
        return (
          <Link
            key={key}
            href={href}
            aria-current={isActive ? "page" : undefined}
            className={cn(
              "flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium transition-colors",
              isActive
                ? "bg-violet-500/10 text-violet-700"
                : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
            )}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
            {t.frontDesk.nav[key]}
          </Link>
        );
      })}
    </nav>
  );
}

export default function FrontDeskShellLayout({ children }: { children: ReactNode }) {
  return (
    <FrontDeskGuard>
      <FrontDeskHospitalProvider>
        <div className="min-h-screen flex w-full max-w-[100rem] mx-auto bg-background">
          <FrontDeskSidebar />
          <div className="flex-1 flex flex-col min-w-0">
            <FrontDeskHeader />
            <FrontDeskMobileNav />
            <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
              {children}
            </main>
          </div>
        </div>
      </FrontDeskHospitalProvider>
    </FrontDeskGuard>
  );
}
