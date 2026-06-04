"use client";

/**
 * Lab & Pathology portal shell (L1-D).
 *
 * Chrome for the entire `(lab)` route group:
 *   1. AdminGuard — gates on `admin` for now (dedicated lab roles —
 *      lab_tech / phlebotomist / pathologist — are a later auth slice;
 *      the backend already accepts the calls and attributes audit rows).
 *   2. A left sidebar (brand + nav), a sticky header (title + language
 *      toggle + user chip + sign-out), and a mobile nav strip — mirroring
 *      the front-desk shell so staff surfaces share one visual language.
 */

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FlaskConical, LayoutDashboard, ClipboardCheck, ScanLine, Activity, FlaskRound, Home, Microscope, History, LogOut, ChevronRight } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { LanguageToggle } from "@/components/layout/LanguageToggle";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/lab", icon: LayoutDashboard, key: "dashboard" as const, exact: true },
  { href: "/lab/accession", icon: ScanLine, key: "accession" as const },
  { href: "/lab/validations", icon: ClipboardCheck, key: "validations" as const },
  { href: "/lab/home-collections", icon: Home, key: "home" as const },
  { href: "/lab/histopath", icon: Microscope, key: "histopath" as const },
  { href: "/lab/qc", icon: Activity, key: "qc" as const },
  { href: "/lab/reagents", icon: FlaskRound, key: "reagents" as const },
  { href: "/lab/audit", icon: History, key: "audit" as const },
];

function isActivePath(pathname: string, href: string, exact?: boolean): boolean {
  return exact ? pathname === href : pathname === href || pathname.startsWith(href + "/");
}

function LabSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <aside
      aria-label="Lab navigation"
      className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden"
    >
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <LogoText size="md" tagline={false} />
            <p className="text-[9px] text-teal-600 font-semibold tracking-wider uppercase mt-1">
              {t.lab.eyebrow}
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
                  ? "bg-teal-500/10 text-teal-700"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1">{t.lab.nav[key]}</span>
              {isActive && <ChevronRight className="h-3.5 w-3.5 text-teal-600" aria-hidden />}
            </Link>
          );
        })}
      </nav>
      <div className="p-3 border-t">
        <Link
          href="/staff-portal"
          className="block text-center text-xs text-muted-foreground hover:text-primary transition-colors py-1"
        >
          ← {t.lab.staffPortal}
        </Link>
      </div>
    </aside>
  );
}

function LabHeader() {
  const { t } = useI18n();
  const router = useRouter();
  const clearAuth = useAppStore((s) => s.clearAuth);
  const displayName = useAppStore((s) => s.displayName);
  const username = useAppStore((s) => s.username);

  function handleSignOut() {
    clearAuth();
    router.replace("/staff-login?portal=lab");
  }

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden">
      <div className="flex items-center gap-2 min-w-0">
        <FlaskConical className="h-5 w-5 text-teal-600 shrink-0" aria-hidden />
        <span className="font-semibold text-foreground truncate">{t.lab.portal}</span>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <LanguageToggle />
        {(displayName || username) && (
          <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full bg-teal-500/5 border border-teal-500/15">
            <div className="h-6 w-6 rounded-full bg-teal-500/15 flex items-center justify-center">
              <FlaskConical className="h-3.5 w-3.5 text-teal-600" aria-hidden />
            </div>
            <div className="flex flex-col leading-tight">
              <span className="text-xs font-semibold text-foreground">{displayName ?? username}</span>
              <span className="text-[10px] text-muted-foreground">{t.lab.greeting}</span>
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
          {t.lab.signOut}
        </Button>
      </div>
    </header>
  );
}

function LabMobileNav() {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <nav
      aria-label="Lab navigation"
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
                ? "bg-teal-500/10 text-teal-700"
                : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
            )}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
            {t.lab.nav[key]}
          </Link>
        );
      })}
    </nav>
  );
}

export default function LabShellLayout({ children }: { children: ReactNode }) {
  return (
    <AdminGuard allow={["admin"]} portal="lab">
      <div className="min-h-screen flex w-full max-w-[100rem] mx-auto bg-background">
        <LabSidebar />
        <div className="flex-1 flex flex-col min-w-0">
          <LabHeader />
          <LabMobileNav />
          <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
            {children}
          </main>
        </div>
      </div>
    </AdminGuard>
  );
}
