"use client";

import { useMemo } from "react";
import { usePathname } from "next/navigation";
import { ChevronRight, LogOut, User, Bell } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { useI18n } from "@/lib/hooks/useI18n";
import { useSignOut } from "@/lib/hooks/useSignOut";
import { useAppStore } from "@/lib/store";
import { notificationsApi } from "@/lib/api";
import { MobileNavTrigger } from "./PatientMobileNav";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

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

export function PatientHeader() {
  const { t } = useI18n();
  const pathname = usePathname();
  const signOut = useSignOut();

  const displayName = useAppStore((s) => s.displayName);
  const mobile      = useAppStore((s) => s.mobile);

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

  function handleSignOut() {
    void signOut();
  }

  const nameLabel = displayName ?? (mobile ? `+91 ${mobile}` : "Patient");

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

      {/* Right actions */}
      <div className="flex items-center gap-2 shrink-0">
        <PatientNotificationBell />

        {/* Patient user chip */}
        <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full bg-blue-500/5 border border-blue-500/15">
          <div className="h-6 w-6 rounded-full bg-blue-500/15 flex items-center justify-center">
            <User className="h-3.5 w-3.5 text-blue-600" aria-hidden />
          </div>
          <div className="flex flex-col leading-tight">
            <span className="text-xs font-semibold text-foreground">{nameLabel}</span>
            {mobile && displayName && (
              <span className="text-[10px] text-muted-foreground">+91 {mobile}</span>
            )}
          </div>
        </div>

        <Button
          variant="ghost"
          size="sm"
          onClick={handleSignOut}
          className="text-muted-foreground hover:text-destructive"
        >
          <LogOut className="h-4 w-4 mr-1.5" aria-hidden />
          {t.nav.logout}
        </Button>
      </div>
    </header>
  );
}
