"use client";

/**
 * PatientUserMenu — shared "name chip + dropdown" widget for the
 * signed-in patient.
 *
 * Originally lived inline inside `PatientHeader.tsx` for the
 * `/portal/*` shell. Extracted in M19.8 so the public Navbar can
 * surface the same chip when a patient is signed in, instead of a
 * generic "Patient Portal" link + a separate logout icon. The two
 * surfaces share state + behaviour so signing out from the public
 * Navbar feels identical to signing out from inside the portal.
 *
 * Behaviour
 * ---------
 * - Reads `displayName` from Zustand for instant paint, and verifies it
 *   against the `["portal","dashboard","self"]` query (the dashboard
 *   page's "acting as self" cache entry, so it's free when the dashboard
 *   is cached). A mismatch — stale localStorage, account switch — is
 *   corrected from the server response.
 * - Renders a name chip with a User icon + chevron. Tapping toggles
 *   a dropdown with "My Profile" → `/portal/profile` and "Logout"
 *   (uses `useSignOut` so the refresh token is revoked server-side).
 * - Closes on outside click, Escape, and route change.
 * - Hidden on screens `<sm` by default (`hidden sm:block`). On mobile,
 *   parent layouts render their own drawer / stacked menu — pass
 *   `responsiveHidden={false}` to force-show inline.
 *
 * If the patient is signed out, this component renders `null`. The
 * Navbar is responsible for showing its own "Login" CTA when there's
 * no token.
 */

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, LogOut, User } from "lucide-react";

import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { useSignOut } from "@/lib/hooks/useSignOut";
import { portalApi } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * Resolve the best name to show for the signed-in patient.
 *
 * Order:
 *   1. `displayName` from Zustand (set at registration, or by a previous
 *      render that hydrated it) — instant paint, then verified below.
 *   2. Live `/me/dashboard` query — pinned to the dashboard page's
 *      "acting as self" cache entry (`["portal","dashboard","self"]`).
 *   3. `+91 mobile` fallback while the dashboard request is in flight.
 *   4. Literal "Patient" if nothing else is available.
 *
 * The query stays enabled even when a stored name exists: `displayName`
 * is persisted to localStorage, so it can go stale (or belong to a
 * previous account on this device). Whenever the server disagrees, the
 * fresh name wins and is written back. While the caregiver is
 * "acting for" a dependent the fetch is paused — the api layer would
 * attach `X-Acting-For` and return the dependent's dashboard, and this
 * chip must always show the signed-in user, not the dependent.
 */
export function usePatientDisplayName() {
  const storedName = useAppStore((s) => s.displayName);
  const mobile     = useAppStore((s) => s.mobile);
  const patientId  = useAppStore((s) => s.patientId);
  const token      = useAppStore((s) => s.token);
  const acting     = useAppStore((s) => s.activeDependentId);

  const { data } = useQuery({
    queryKey: ["portal", "dashboard", "self"],
    queryFn: portalApi.dashboard,
    enabled: !!token && !!patientId && !acting,
    staleTime: 5 * 60_000,
  });

  // Write the verified name back into the store (and localStorage) so
  // the next paint is instant and other surfaces can reuse it.
  useEffect(() => {
    const fetched = data?.patient?.name;
    if (fetched && fetched !== storedName) {
      useAppStore.setState({ displayName: fetched });
    }
  }, [data, storedName]);

  return storedName
      ?? data?.patient?.name
      ?? (mobile ? `+91 ${mobile}` : "Patient");
}

interface PatientUserMenuProps {
  /**
   * Tailwind `hidden`-style responsive wrapper. Defaults to hidden
   * `<sm` (Patient portal pattern — mobile users see the drawer).
   * Pass `false` to render inline at every breakpoint.
   */
  responsiveHidden?: boolean;
  /** Hook for parents that want a notification when the dropdown opens. */
  onOpenChange?: (open: boolean) => void;
}

export function PatientUserMenu({
  responsiveHidden = true,
  onOpenChange,
}: PatientUserMenuProps = {}) {
  const { t } = useI18n();
  const pathname = usePathname();
  const signOut = useSignOut();

  const mobile     = useAppStore((s) => s.mobile);
  const patientId  = useAppStore((s) => s.patientId);
  const token      = useAppStore((s) => s.token);
  const nameLabel  = usePatientDisplayName();

  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // Notify parent on toggle.
  useEffect(() => { onOpenChange?.(open); }, [open, onOpenChange]);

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

  // Close on route change so the dropdown doesn't linger after navigation.
  useEffect(() => { setOpen(false); }, [pathname]);

  // Signed-out short-circuit. The Navbar shows its own "Login" CTA
  // when this component returns null.
  if (!token || !patientId) return null;

  // Hide the "+91 …" secondary line when the name IS the phone — keeps
  // the chip from showing the same number twice. We treat any label
  // starting with "+91 " as the phone-only fallback.
  const showPhoneLine = !!mobile && !nameLabel.startsWith("+91 ");

  return (
    <div
      ref={wrapperRef}
      className={cn("relative", responsiveHidden && "hidden sm:block")}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className={cn(
          "flex items-center gap-2 px-3 py-1.5 rounded-full",
          "bg-blue-500/5 border border-blue-500/15 hover:bg-blue-500/10 transition-colors",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40",
        )}
      >
        <div className="h-6 w-6 rounded-full bg-blue-500/15 flex items-center justify-center">
          <User className="h-3.5 w-3.5 text-blue-600" aria-hidden />
        </div>
        <div className="flex flex-col leading-tight text-left">
          <span className="text-xs font-semibold text-foreground truncate max-w-[140px]">
            {nameLabel}
          </span>
          {showPhoneLine && (
            <span className="text-[10px] text-muted-foreground">+91 {mobile}</span>
          )}
        </div>
        <ChevronDown
          className={cn(
            "h-3.5 w-3.5 text-muted-foreground transition-transform",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>

      {/* Dropdown menu */}
      {open && (
        <div
          role="menu"
          className={cn(
            "absolute right-0 top-full mt-2 w-56 z-50",
            "rounded-lg border bg-background shadow-lg",
            "animate-in fade-in slide-in-from-top-1 duration-150",
          )}
        >
          {/* Identity header inside the menu */}
          <div className="px-3 py-2.5 border-b">
            <p className="text-sm font-semibold truncate">{nameLabel}</p>
            {showPhoneLine && (
              <p className="text-[11px] text-muted-foreground">+91 {mobile}</p>
            )}
          </div>

          <div className="p-1">
            <Link
              href="/portal"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <User className="h-4 w-4 text-blue-600" aria-hidden />
              <span className="flex-1">{t.nav.portal}</span>
            </Link>

            <Link
              href="/portal/profile"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <User className="h-4 w-4 text-blue-600" aria-hidden />
              <span className="flex-1">{t.portal.profile}</span>
            </Link>

            <button
              type="button"
              role="menuitem"
              onClick={() => { setOpen(false); void signOut(); }}
              className={cn(
                "w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm transition-colors",
                "text-muted-foreground hover:bg-destructive/10 hover:text-destructive",
              )}
            >
              <LogOut className="h-4 w-4" aria-hidden />
              <span className="flex-1 text-left">{t.nav.logout}</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
