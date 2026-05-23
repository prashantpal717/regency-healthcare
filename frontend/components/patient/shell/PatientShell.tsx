"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { PatientSidebar } from "./PatientSidebar";
import { PatientHeader } from "./PatientHeader";
import { PatientMobileNav } from "./PatientMobileNav";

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
      <PatientSidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <PatientHeader />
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
