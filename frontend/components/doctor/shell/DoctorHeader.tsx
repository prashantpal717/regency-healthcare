"use client";

import { useMemo } from "react";
import { usePathname } from "next/navigation";
import { ChevronRight, Stethoscope } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { StaffUserMenu } from "@/components/layout/StaffUserMenu";
import { cn } from "@/lib/utils";
import { NotificationBell } from "./NotificationBell";

/**
 * Slim header above the doctor portal main area.
 *
 * Renders breadcrumb, the real-time `NotificationBell` (Phase 5, polls
 * every 30 s), and the consolidated profile dropdown (profile + portal
 * home + logout) — see docs/portal-design-system.md §5.
 */
export function DoctorHeader() {
  const { t } = useI18n();
  const pathname = usePathname();

  const breadcrumb = useMemo(() => {
    const segments = pathname.split("/").filter(Boolean); // ["doctor", "queue", ...]
    if (segments.length === 0) return [{ key: "doctor", label: t.doctor.shell.portal }];
    const out: { key: string; label: string }[] = [
      { key: "doctor", label: t.doctor.shell.portal },
    ];
    if (segments[1] && segments[1] in t.doctor.nav) {
      out.push({
        key: segments[1],
        label: t.doctor.nav[segments[1] as keyof typeof t.doctor.nav],
      });
    }
    return out;
  }, [pathname, t]);

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden">
      {/* Breadcrumb */}
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm min-w-0 overflow-hidden">
        {breadcrumb.map((seg, i) => (
          <span key={seg.key} className="flex items-center gap-1.5 min-w-0">
            {i > 0 && <ChevronRight className="h-3.5 w-3.5 text-muted-foreground shrink-0" aria-hidden />}
            <span
              className={cn(
                "truncate",
                i === breadcrumb.length - 1
                  ? "font-semibold text-foreground"
                  : "text-muted-foreground"
              )}
            >
              {seg.label}
            </span>
          </span>
        ))}
      </nav>

      {/* Right actions — bell + consolidated profile dropdown (no standalone Sign Out). */}
      <div className="flex items-center gap-2 shrink-0">
        <NotificationBell />
        <StaffUserMenu
          accent="emerald"
          icon={Stethoscope}
          portalHomeHref="/doctor/dashboard"
          portalHomeLabel={t.doctor.shell.portal}
          loginRedirect="/staff-login?portal=doctor"
        />
      </div>
    </header>
  );
}
