"use client";

/**
 * PortalLogoBar — sticky top bar shared by every staff portal under
 * `app/(admin)/*`.
 *
 * Layout:
 *
 *   ┌──────────────────────────────────────────────────────────────────┐
 *   │  [Regency logo]                          [Lang]  [User chip ▾]  │
 *   └──────────────────────────────────────────────────────────────────┘
 *
 * Right side:
 *   - LanguageToggle — language switcher (same as public site)
 *   - StaffUserMenu  — clickable name + role chip. Dropdown contains:
 *        • Identity block (name + email + role)
 *        • "Edit profile" → /staff/profile
 *        • "Sign out"     → revokes refresh token, clears auth, → /staff-login
 *
 * Why this replaces the in-page `<PortalHeader>` chrome:
 *   The old PortalHeader rendered a "← Staff Portal" back-link + a
 *   duplicate user chip on every admin page. Pharmacy operators asked
 *   to consolidate sign-out + profile into the logo bar so the page
 *   body is dedicated to the work surface. PortalHeader has been
 *   removed from all admin pages — this bar is now the single source
 *   of staff identity + actions across operations / pharmacy / nurse /
 *   grievance / staff-portal.
 *
 * Visibility rules:
 *   - The user menu only renders when there's a signed-in staff member
 *     (a token + role !== "patient" in the store). On the staff-login
 *     page itself the right side is empty.
 *   - The whole bar is `print:hidden` so invoice / dispense printouts
 *     don't waste paper on the chrome.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import { ChevronDown, LogOut, User } from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { LanguageToggle } from "@/components/layout/LanguageToggle";
import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { patientAuthApi } from "@/lib/api";
import { cn } from "@/lib/utils";

const STAFF_ROLE_LABELS: Record<string, string> = {
  admin:              "Administrator",
  doctor:             "Clinician",
  pharmacist:         "Pharmacy Staff",
  senior_pharmacist:  "Senior Pharmacist",
  inventory_manager:  "Inventory Manager",
  nurse:              "Nursing Staff",
};

/**
 * StaffUserMenu — name+role chip on the right of the logo bar.
 *
 * Mirrors the patient-portal UserMenu pattern (chip → dropdown with
 * profile link + sign out) so the two portals feel like one product.
 * Pure useState + outside-click + Escape — no Radix/Popover dependency.
 */
function StaffUserMenu() {
  const { t } = useI18n();
  const router = useRouter();
  const pathname = usePathname();

  const displayName = useAppStore((s) => s.displayName);
  const username    = useAppStore((s) => s.username);
  const role        = useAppStore((s) => s.role);
  const token       = useAppStore((s) => s.token);
  const refreshToken = useAppStore((s) => s.refreshToken);
  const clearAuth   = useAppStore((s) => s.clearAuth);

  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // Close on outside-click.
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);

  // Close on Escape.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  // Close on route change.
  useEffect(() => { setOpen(false); }, [pathname]);

  // Hide entirely for unauthenticated visitors / patient sessions
  // (they shouldn't see staff chrome).
  if (!token || !role || role === "patient") return null;

  const label = displayName || username || "Staff";
  const roleLabel = STAFF_ROLE_LABELS[role] ?? role;

  async function handleSignOut() {
    setOpen(false);
    // Fire-and-forget revoke. `patientAuthApi.logout` swallows network
    // failures internally so the local clear always runs — the backend
    // route is role-agnostic so this works for staff too.
    if (refreshToken) {
      await patientAuthApi.logout(refreshToken);
    }
    clearAuth();
    router.replace("/staff-login");
  }

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className={cn(
          "flex items-center gap-2 px-2.5 sm:px-3 py-1.5 rounded-full",
          "bg-primary/5 border border-primary/15 hover:bg-primary/10 transition-colors",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40",
        )}
      >
        <div className="h-6 w-6 rounded-full bg-primary/15 flex items-center justify-center shrink-0">
          <User className="h-3.5 w-3.5 text-primary" aria-hidden />
        </div>
        <div className="hidden sm:flex flex-col leading-tight text-left">
          <span className="text-xs font-semibold text-foreground truncate max-w-[140px]">
            {label}
          </span>
          <span className="text-[10px] text-muted-foreground truncate max-w-[140px]">
            {roleLabel}
          </span>
        </div>
        <ChevronDown
          className={cn(
            "h-3.5 w-3.5 text-muted-foreground transition-transform shrink-0",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>

      {open && (
        <div
          role="menu"
          className={cn(
            "absolute right-0 top-full mt-2 w-64 z-50",
            "rounded-lg border bg-background shadow-lg",
            "animate-in fade-in slide-in-from-top-1 duration-150",
          )}
        >
          {/* Identity header */}
          <div className="px-3 py-2.5 border-b">
            <p className="text-sm font-semibold truncate">{label}</p>
            {username && (
              <p className="text-[11px] text-muted-foreground truncate">@{username}</p>
            )}
            <p className="text-[10px] text-muted-foreground mt-0.5">{roleLabel}</p>
          </div>

          <div className="p-1">
            <Link
              href="/staff/profile"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <User className="h-4 w-4 text-primary" aria-hidden />
              <span className="flex-1">{t.staffPortal.editProfile}</span>
            </Link>

            <button
              type="button"
              role="menuitem"
              onClick={handleSignOut}
              className={cn(
                "w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm transition-colors",
                "text-muted-foreground hover:bg-destructive/10 hover:text-destructive",
              )}
            >
              <LogOut className="h-4 w-4" aria-hidden />
              <span className="flex-1 text-left">{t.staffLogin.signOut}</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function PortalLogoBar() {
  const { t } = useI18n();

  return (
    <header className="sticky top-0 z-40 w-full border-b bg-background/95 backdrop-blur print:hidden">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center justify-between gap-3">
        <Link
          href="/home"
          className="group flex items-center gap-2 shrink-0"
          aria-label={t.common.appName}
        >
          <LogoMark size="sm" />
          <LogoText size="md" className="hidden sm:flex" />
          <span className="sm:hidden text-sm font-bold tracking-tight">
            <span className="bg-clip-text text-transparent bg-gradient-to-br from-slate-700 to-blue-600 dark:from-slate-200 dark:to-cyan-400">
              RH
            </span>
          </span>
        </Link>

        <div className="flex items-center gap-2 shrink-0">
          <LanguageToggle />
          <StaffUserMenu />
        </div>
      </div>
    </header>
  );
}
