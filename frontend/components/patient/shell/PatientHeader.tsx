"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import Link from "next/link";
import { ChevronRight, Bell } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { notificationsApi } from "@/lib/api";
import { MobileNavTrigger } from "./PatientMobileNav";
import { ProfileSwitcher } from "@/components/caregiver/ProfileSwitcher";
// M19.8 — `UserMenu` + `usePatientDisplayName` extracted into a shared
// component so the public Navbar can render the same chip + dropdown
// when a patient is signed in. The portal header is now a thin wrapper.
import { PatientUserMenu } from "@/components/patient/PatientUserMenu";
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

// `UserMenu` + `usePatientDisplayName` moved to
// `components/patient/PatientUserMenu.tsx` in M19.8 so the public
// Navbar can render the identical chip when a patient is signed in.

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
        <PatientUserMenu />
      </div>
    </header>
  );
}
