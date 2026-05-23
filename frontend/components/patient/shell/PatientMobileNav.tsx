"use client";

/**
 * Patient portal mobile navigation.
 *
 * Two surfaces:
 *   1. **Trigger button** (`<MobileNavTrigger>`) — a hamburger button to
 *      drop into `PatientHeader` on `<lg`. Opens the drawer.
 *   2. **Drawer** (`<PatientMobileNav>`) — full-height slide-in overlay
 *      with the same nav links + sign-out as `PatientSidebar`, plus a
 *      backdrop that closes on click.
 *
 * State lives in this module via a tiny Zustand-free `useState` pair —
 * both `MobileNavTrigger` and `PatientMobileNav` read/write through a
 * shared `useMobileNav` hook so they can sit in different parts of the
 * tree without prop-drilling.
 *
 * Auto-closes on route change, on Escape, and on backdrop click.
 */

import { useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { create } from "zustand";
import {
  LayoutDashboard, Activity, Pill, FileText, TestTube2,
  Calendar, Receipt, User, ChevronRight, LogOut, Menu, X,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useSignOut } from "@/lib/hooks/useSignOut";
import { useAppStore } from "@/lib/store";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// ── Shared open/close state (tiny one-key store) ───────────────────────────

interface MobileNavState {
  open: boolean;
  setOpen: (v: boolean) => void;
}

const useMobileNav = create<MobileNavState>((set) => ({
  open: false,
  setOpen: (v) => set({ open: v }),
}));

// ── Nav definition — kept in sync with PatientSidebar ──────────────────────

// Mobile drawer mirrors the desktop sidebar. Notifications + Profile were
// removed in May 2026 — the header bell drives notifications and the
// header user-chip drives profile/logout. The drawer footer keeps a
// dedicated Profile link + Logout button so mobile users don't have to
// hunt for them in the cramped header bar.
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

// ── Trigger button (used in PatientHeader on <lg) ──────────────────────────

export function MobileNavTrigger({ className }: { className?: string }) {
  const open = useMobileNav((s) => s.open);
  const setOpen = useMobileNav((s) => s.setOpen);
  const { t } = useI18n();

  return (
    <Button
      variant="ghost"
      size="icon"
      className={cn("lg:hidden", className)}
      onClick={() => setOpen(!open)}
      aria-label={open ? t.a11y.closeMenu : t.a11y.openMenu}
      aria-expanded={open}
      aria-controls="patient-mobile-nav"
    >
      {open ? <X className="h-5 w-5" aria-hidden /> : <Menu className="h-5 w-5" aria-hidden />}
    </Button>
  );
}

// ── Drawer (mounted once at the PatientShell root) ─────────────────────────

export function PatientMobileNav() {
  const { t } = useI18n();
  const pathname = usePathname();
  const open = useMobileNav((s) => s.open);
  const setOpen = useMobileNav((s) => s.setOpen);
  const signOut = useSignOut();
  const displayName = useAppStore((s) => s.displayName);
  const mobile = useAppStore((s) => s.mobile);

  // Auto-close on route change.
  useEffect(() => { setOpen(false); }, [pathname, setOpen]);

  // Close on Escape.
  useEffect(() => {
    if (!open) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, setOpen]);

  // Lock body scroll while open so the backdrop is the real boundary.
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, [open]);

  if (!open) return null;

  return (
    <div className="lg:hidden fixed inset-0 z-50 print:hidden" id="patient-mobile-nav">
      {/* Backdrop */}
      <button
        type="button"
        aria-label={t.a11y.closeMenu}
        onClick={() => setOpen(false)}
        className="absolute inset-0 bg-black/40 backdrop-blur-sm animate-in fade-in duration-200"
      />

      {/* Drawer panel */}
      <aside
        aria-label="Patient portal navigation"
        className="absolute left-0 top-0 bottom-0 w-72 max-w-[85vw] bg-background border-r shadow-2xl flex flex-col animate-in slide-in-from-left duration-300"
      >
        {/* Brand */}
        <div className="p-4 border-b flex items-center justify-between">
          <div className="group flex items-center gap-3 min-w-0">
            <LogoMark size="sm" />
            <div className="min-w-0">
              <LogoText size="md" tagline={false} />
              <p className="text-[9px] text-muted-foreground tracking-wider uppercase mt-1">
                Patient Portal
              </p>
            </div>
          </div>
          <Button variant="ghost" size="icon" onClick={() => setOpen(false)} aria-label={t.a11y.closeMenu}>
            <X className="h-4 w-4" aria-hidden />
          </Button>
        </div>

        {/* Nav */}
        <nav className="flex-1 overflow-y-auto px-2 py-3 space-y-0.5" aria-label="Portal navigation">
          {NAV.map((item) => {
            const { href, icon: Icon, key } = item;
            const isActive = ("exact" in item && item.exact)
              ? pathname === href
              : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                prefetch
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "group flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors",
                  isActive
                    ? "bg-blue-500/10 text-blue-700"
                    : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                )}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden />
                <span className="flex-1">{t.portal[key as NavKey]}</span>
                {isActive && <ChevronRight className="h-3.5 w-3.5 text-blue-600" aria-hidden />}
              </Link>
            );
          })}
        </nav>

        {/* Footer — patient info + profile link + logout. Mobile-only
            mirror of the desktop header's user-chip dropdown. */}
        <div className="p-3 border-t space-y-1.5">
          {(displayName || mobile) && (
            <div className="px-3 py-2 rounded-md bg-muted/50">
              <p className="text-xs font-medium truncate">{displayName ?? "Patient"}</p>
              {mobile && <p className="text-[11px] text-muted-foreground">+91 {mobile}</p>}
            </div>
          )}
          <Link
            href="/portal/profile"
            className="flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground"
          >
            <User className="h-4 w-4" aria-hidden />
            {t.portal.profile}
          </Link>
          <Button
            variant="ghost"
            className="w-full justify-start gap-3 text-muted-foreground hover:text-destructive text-sm h-9"
            onClick={() => void signOut()}
          >
            <LogOut className="h-4 w-4" aria-hidden />
            {t.nav.logout}
          </Button>
        </div>
      </aside>
    </div>
  );
}
