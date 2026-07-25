"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Users, X } from "lucide-react";

import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { useQueryClient } from "@tanstack/react-query";
import { PatientSidebar } from "./PatientSidebar";
import { PatientHeader } from "./PatientHeader";
import { PatientMobileNav } from "./PatientMobileNav";

// Persists the desktop sidebar's collapsed/expanded preference across visits
// (mirrors the staff shell's rh-staff-sidebar-collapsed key).
const COLLAPSE_KEY = "rh-patient-sidebar-collapsed";

/**
 * Layout chrome for the entire (portal) route group.
 *
 * Mirrors DoctorShell: left sidebar (brand + nav) and a sticky top header
 * (breadcrumb + notification bell + user-menu dropdown). The public Navbar
 * is NOT rendered here — the patient portal is a fully self-contained
 * authenticated workspace.
 *
 * Performance — eager route prefetch
 * ----------------------------------
 * The instant the shell mounts (i.e. as soon as the patient lands on any
 * portal page) we tell Next.js to prefetch every other portal route. This
 * makes side-bar navigation feel instant on click because the destination
 * chunk + RSC payload is already in the browser cache.
 *
 * Why here (not on Link hover)?
 *   • `<Link>` prefetch behaviour differs between dev (lazy) and prod
 *     (eager). Doing it explicitly in code gives us the same fast
 *     navigation in both environments.
 *   • A patient who's signed in is almost certainly going to visit at
 *     least 2 portal sections in a session, so prefetching the whole
 *     handful pays for itself.
 */
const PORTAL_PREFETCH_ROUTES = [
  "/portal",
  "/portal/vitals",
  "/portal/medications",
  "/portal/prescriptions",
  "/portal/reports",
  "/portal/appointments",
  "/portal/billing",
  "/portal/notifications",
  "/portal/profile",
] as const;

export function PatientShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  // Centralised auth gate — runs once for the whole portal route group
  // instead of having every page call useRequireAuth() independently.
  // The per-page calls are still kept for safety + backwards compat; they
  // become near-zero-cost since the hook just reads a Zustand selector.
  const { isAuthenticated } = useRequireAuth();

  const [collapsed, setCollapsed] = useState(false);

  // Rehydrate the collapse preference after mount (avoids SSR mismatch).
  useEffect(() => {
    setCollapsed(window.localStorage.getItem(COLLAPSE_KEY) === "1");
  }, []);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((c) => {
      window.localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1");
      return !c;
    });
  }, []);

  useEffect(() => {
    if (!isAuthenticated) return;
    // Fire-and-forget — prefetch is non-blocking and idempotent. Wrapped in
    // an effect (not at render time) so it doesn't run during SSR.
    PORTAL_PREFETCH_ROUTES.forEach((href) => {
      try { router.prefetch(href); } catch { /* noop — best effort */ }
    });
  }, [router, isAuthenticated]);

  // While unauthenticated, render nothing — useRequireAuth already kicked
  // off the redirect. This prevents the sidebar + header from briefly
  // flashing for users who don't have a session.
  if (!isAuthenticated) return null;

  return (
    <div className="min-h-screen flex w-full max-w-[100rem] mx-auto">
      <PatientSidebar collapsed={collapsed} onToggleCollapsed={toggleCollapsed} />
      <div className="flex-1 flex flex-col min-w-0">
        <PatientHeader />
        <ManagingBanner />
        <main
          id="main-content"
          className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8"
        >
          {children}
        </main>
      </div>
      {/* Mobile-only slide-in drawer. Toggle lives in PatientHeader. */}
      <PatientMobileNav />
    </div>
  );
}


/**
 * Sticky amber strip rendered directly below the header when the
 * caregiver is acting as a dependent. Two jobs:
 *   1. Permanent visual reminder that the data shown is the dependent's,
 *      not the caregiver's own — prevents the "wait, why is this
 *      showing my BP?" confusion the user reported.
 *   2. One-click exit back to "My Profile" without hunting through the
 *      ProfileSwitcher dropdown.
 */
function ManagingBanner() {
  const activeId   = useAppStore((s) => s.activeDependentId);
  const activeName = useAppStore((s) => s.activeDependentName);
  const setActive  = useAppStore((s) => s.setActiveDependent);
  const qc         = useQueryClient();

  if (!activeId) return null;

  function exit() {
    setActive(null);
    // refetchType: "none" — same reasoning as ProfileSwitcher's
    // switchToDependent: an eager refetch here would run against the
    // still-mounted, old-keyed ("portal", ..., <dependent id>) query
    // observer using the *already-cleared* store, caching the caregiver's
    // own data under the dependent's key. The new "self" key mounts on
    // next render and fetches fresh on its own.
    qc.invalidateQueries({ queryKey: ["portal"], refetchType: "none" });
    qc.invalidateQueries({ queryKey: ["billing"] });
    qc.invalidateQueries({ queryKey: ["lab-reports"] });
    qc.invalidateQueries({ queryKey: ["prescriptions"] });
    qc.invalidateQueries({ queryKey: ["notifications"] });
    qc.invalidateQueries({ queryKey: ["appointments"] });
  }

  return (
    <div className="sticky top-0 z-20 bg-amber-500/95 text-white text-xs py-1.5 px-4 backdrop-blur flex items-center justify-between shadow-sm">
      <span className="flex items-center gap-2 font-semibold">
        <Users className="h-3.5 w-3.5" aria-hidden />
        <span className="hidden sm:inline">You're managing</span>
        <span className="font-bold">{activeName ?? "a dependent"}</span>
        <span className="hidden sm:inline opacity-90">
          — every page below shows their records.
        </span>
      </span>
      <button
        type="button"
        onClick={exit}
        className="inline-flex items-center gap-1 rounded-full bg-white/15 hover:bg-white/25 px-2 py-0.5 text-[11px] font-semibold transition-colors"
      >
        <X className="h-3 w-3" aria-hidden />
        Back to my profile
      </button>
    </div>
  );
}
