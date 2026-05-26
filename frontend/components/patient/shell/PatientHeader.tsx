"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import Link from "next/link";
import { ChevronDown, ChevronRight, LogOut, User, Bell } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import { useI18n } from "@/lib/hooks/useI18n";
import { useSignOut } from "@/lib/hooks/useSignOut";
import { useAppStore } from "@/lib/store";
import { notificationsApi, portalApi } from "@/lib/api";
import { MobileNavTrigger } from "./PatientMobileNav";
import { ProfileSwitcher } from "@/components/caregiver/ProfileSwitcher";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Bell icon + unread badge.
 *
 * The sole entry point to /portal/notifications now that the sidebar
 * link was retired in May 2026. Polls the unread count every 30 s so
 * patients see fresh appointment reminders / lab-ready alerts without
 * a manual refresh.
 */
function PatientNotificationBell() {
  const patientId = useAppStore((s) => s.patientId);

  const { data } = useQuery({
    queryKey: ["patient-notifications-count", patientId],
    queryFn: () => notificationsApi.unreadCount(patientId!),
    enabled: !!patientId,
    refetchInterval: 30_000,
  });

  const unread = data?.unread_count ?? 0;

  return (
    <Link
      href="/portal/notifications"
      aria-label={unread > 0 ? `${unread} unread notifications` : "Notifications"}
    >
      <Button variant="ghost" size="icon" className="relative group">
        <Bell className={cn(
          "h-4 w-4 transition-transform group-hover:scale-110",
          unread > 0 && "text-blue-600",
        )} aria-hidden />
        {unread > 0 && (
          <>
            {/* Pulsing halo behind the badge so unread notifications get
                noticed even with the count clipped to a single glyph. */}
            <span
              aria-hidden
              className="absolute -top-0.5 -right-0.5 h-[18px] min-w-[18px] rounded-full bg-rose-500/40 motion-safe:animate-ping"
            />
            <span className="absolute -top-0.5 -right-0.5 h-[18px] min-w-[18px] flex items-center justify-center rounded-full bg-gradient-to-br from-rose-500 to-rose-600 text-white text-[10px] font-bold px-1 leading-none shadow-md shadow-rose-500/30">
              {unread > 99 ? "99+" : unread}
            </span>
          </>
        )}
      </Button>
    </Link>
  );
}

/**
 * UserMenu — clickable name chip that drops down into a small menu with
 * "My Profile" and "Logout". Replaces the previous always-visible
 * standalone Logout button so the header bar stays uncluttered.
 *
 * Implementation notes:
 *   • Pure useState + outside-click + Escape — no Radix/Popover dep.
 *   • Auto-closes on route change so navigating to /portal/profile
 *     doesn't leave a stale dropdown hovering.
 *   • Hidden on <sm screens — mobile users get profile/logout via the
 *     hamburger drawer footer instead.
 */
/**
 * Hook: resolve the best name to show for the signed-in patient.
 *
 * Resolution order (most-trusted → least):
 *   1. ``displayName`` already in the Zustand auth store — set by
 *      registration or by a previous header render that hydrated it.
 *   2. Live dashboard query — the dashboard endpoint returns
 *      ``patient.name`` (mapped from ``full_name`` server-side). We
 *      subscribe to the same ``["portal","dashboard"]`` query key the
 *      dashboard page uses, so this is free if the dashboard is already
 *      cached, and a single one-off fetch otherwise. The resolved name
 *      is mirrored back into the Zustand store so subsequent renders
 *      (and other components) skip the lookup.
 *   3. ``+91 mobile`` — a friendlier-than-"Patient" fallback while the
 *      first dashboard request is in flight.
 *   4. Literal ``"Patient"`` — only if nothing else is available.
 *
 * Why not store the name at login time?
 *   The auth endpoints (`/auth/otp/verify`, `/auth/patient/register`)
 *   only return tokens; the patient's full name lives on the
 *   ``/patients/me/dashboard`` payload. Hydrating it here keeps auth
 *   responses minimal while still giving the header the right label.
 */
function usePatientDisplayName() {
  const storedName = useAppStore((s) => s.displayName);
  const mobile     = useAppStore((s) => s.mobile);
  const patientId  = useAppStore((s) => s.patientId);
  const token      = useAppStore((s) => s.token);

  const { data } = useQuery({
    queryKey: ["portal", "dashboard"],
    queryFn: portalApi.dashboard,
    // Only fetch if the store doesn't already know the name AND the user
    // is authenticated with a patient role.
    enabled: !storedName && !!token && !!patientId,
    staleTime: 5 * 60_000,
  });

  // When the dashboard query lands, persist the name into the store so
  // every other component (sidebar future-use, prescriptions header, etc.)
  // gets the name without a duplicate query. Runs once per fetch.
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


function UserMenu() {
  const { t } = useI18n();
  const pathname = usePathname();
  const signOut = useSignOut();

  const mobile = useAppStore((s) => s.mobile);
  const nameLabel = usePatientDisplayName();

  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // Close on outside click.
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

  // Hide the secondary "+91 ..." line when nameLabel IS the phone — keeps
  // the chip from showing the same number twice. We treat any label
  // starting with "+91 " as the phone fallback.
  const showPhoneLine = !!mobile && !nameLabel.startsWith("+91 ");

  return (
    <div ref={wrapperRef} className="relative hidden sm:block">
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

export function PatientHeader() {
  const { t } = useI18n();
  const pathname = usePathname();

  const PATH_LABELS: Record<string, string> = {
    vitals:        t.portal.vitals,
    medications:   t.portal.medications,
    prescriptions: t.portal.prescriptions,
    reports:       t.portal.labReports,
    appointments:  t.portal.appointments,
    billing:       t.portal.billing,
    notifications: t.portal.notifications,
    profile:       t.portal.profile,
  };

  const breadcrumb = useMemo(() => {
    const segments = pathname.split("/").filter(Boolean);
    const out: { key: string; label: string }[] = [
      { key: "portal", label: "Patient Portal" },
    ];
    if (segments[1] && segments[1] in PATH_LABELS) {
      out.push({ key: segments[1], label: PATH_LABELS[segments[1]] });
    }
    return out;
  }, [pathname, t]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden">
      {/* Mobile hamburger — only visible <lg, opens PatientMobileNav drawer */}
      <MobileNavTrigger className="-ml-2" />

      {/* Breadcrumb */}
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm min-w-0 overflow-hidden flex-1">
        {breadcrumb.map((seg, i) => (
          <span key={seg.key} className="flex items-center gap-1.5 min-w-0">
            {i > 0 && <ChevronRight className="h-3.5 w-3.5 text-muted-foreground shrink-0" aria-hidden />}
            <span className={cn(
              "truncate",
              i === breadcrumb.length - 1
                ? "font-semibold text-foreground"
                : "text-muted-foreground"
            )}>
              {seg.label}
            </span>
          </span>
        ))}
      </nav>

      {/* Right actions — bell, then user-chip dropdown. Standalone Logout
          button intentionally removed; sign-out lives inside the user
          menu below so the header bar stays uncluttered. */}
      <div className="flex items-center gap-2 shrink-0">
        {/* Caregiver context switcher — only renders something when the
            patient has dependents (or auto-promotes to a discreet
            "Manage someone" chip otherwise). */}
        <ProfileSwitcher />
        <PatientNotificationBell />
        <UserMenu />
      </div>
    </header>
  );
}
