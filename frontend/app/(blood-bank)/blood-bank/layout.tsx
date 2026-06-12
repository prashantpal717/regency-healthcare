"use client";

/**
 * Blood Bank portal shell (Phase 1).
 *
 * Chrome for the entire `(blood-bank)` route group:
 *   1. AdminGuard — gates on `admin` + the two blood-bank roles
 *      (technician / officer). The backend accepts the calls via
 *      `get_optional_user` and attributes audit rows when a token is present.
 *   2. A left sidebar (brand + nav), a sticky header (title + language
 *      toggle + user chip + sign-out), and a mobile nav strip — mirroring the
 *      lab/front-desk shells so staff surfaces share one visual language. The
 *      blood-bank accent is red (the universal blood cue).
 */

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Droplet, LayoutDashboard, Users, HeartPulse, ShieldCheck, Boxes, ClipboardList, BarChart3, Tent, ChevronRight } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { LanguageToggle } from "@/components/layout/LanguageToggle";
import { StaffUserMenu } from "@/components/layout/StaffUserMenu";
import { PageTransition } from "@/components/layout/PageTransition";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/blood-bank", icon: LayoutDashboard, key: "dashboard" as const, exact: true },
  { href: "/blood-bank/donors", icon: Users, key: "donors" as const },
  { href: "/blood-bank/donations", icon: HeartPulse, key: "donations" as const },
  { href: "/blood-bank/screening", icon: ShieldCheck, key: "screening" as const },
  { href: "/blood-bank/requests", icon: ClipboardList, key: "requests" as const },
  { href: "/blood-bank/camps", icon: Tent, key: "camps" as const },
  { href: "/blood-bank/inventory", icon: Boxes, key: "inventory" as const },
  { href: "/blood-bank/analytics", icon: BarChart3, key: "analytics" as const },
];

function isActivePath(pathname: string, href: string, exact?: boolean): boolean {
  return exact ? pathname === href : pathname === href || pathname.startsWith(href + "/");
}

function BloodBankSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <aside
      aria-label="Blood bank navigation"
      className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden"
    >
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <LogoText size="md" tagline={false} />
            <p className="text-[9px] text-red-600 font-semibold tracking-wider uppercase mt-1">
              {t.bloodBank.eyebrow}
            </p>
          </div>
        </div>
      </div>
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
                  ? "bg-red-500/10 text-red-700"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1">{t.bloodBank.nav[key]}</span>
              {isActive && <ChevronRight className="h-3.5 w-3.5 text-red-600" aria-hidden />}
            </Link>
          );
        })}
      </nav>
      <div className="p-3 border-t">
        <Link
          href="/staff-portal"
          className="block text-center text-xs text-muted-foreground hover:text-primary transition-colors py-1"
        >
          ← {t.bloodBank.staffPortal}
        </Link>
      </div>
    </aside>
  );
}

function BloodBankHeader() {
  const { t } = useI18n();
  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden">
      <div className="flex items-center gap-2 min-w-0">
        <Droplet className="h-5 w-5 text-red-600 shrink-0" aria-hidden />
        <span className="font-semibold text-foreground truncate">{t.bloodBank.portal}</span>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <LanguageToggle />
        <StaffUserMenu
          accent="rose"
          icon={Droplet}
          portalHomeHref="/blood-bank"
          portalHomeLabel={t.bloodBank.portal}
          loginRedirect="/staff-login?portal=blood-bank"
        />
      </div>
    </header>
  );
}

function BloodBankMobileNav() {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <nav
      aria-label="Blood bank navigation"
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
                ? "bg-red-500/10 text-red-700"
                : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
            )}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
            {t.bloodBank.nav[key]}
          </Link>
        );
      })}
    </nav>
  );
}

export default function BloodBankShellLayout({ children }: { children: ReactNode }) {
  return (
    <AdminGuard
      allow={["admin", "blood_bank_technician", "blood_bank_officer"]}
      portal="blood-bank"
    >
      <div className="min-h-screen flex w-full max-w-[100rem] mx-auto bg-background">
        <BloodBankSidebar />
        <div className="flex-1 flex flex-col min-w-0">
          <BloodBankHeader />
          <BloodBankMobileNav />
          <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
            <PageTransition>{children}</PageTransition>
          </main>
        </div>
      </div>
    </AdminGuard>
  );
}
