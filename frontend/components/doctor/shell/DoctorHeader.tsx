"use client";

import { useMemo } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Bell, ChevronRight, LogOut, Stethoscope } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Slim header above the doctor portal main area.
 *
 * Renders breadcrumb, a notification-bell stub (real bell lands in Phase 5),
 * a signed-in user chip, and a Sign Out action.
 */
export function DoctorHeader() {
  const { t } = useI18n();
  const router = useRouter();
  const pathname = usePathname();

  const clearAuth   = useAppStore((s) => s.clearAuth);
  const displayName = useAppStore((s) => s.displayName);
  const username    = useAppStore((s) => s.username);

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

  function handleSignOut() {
    clearAuth();
    router.replace("/staff-login?portal=doctor");
  }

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

      {/* Right actions */}
      <div className="flex items-center gap-2 shrink-0">
        {/* Notification bell stub — real component arrives in Phase 5 */}
        <Button
          variant="ghost"
          size="icon"
          className="relative"
          aria-label="Notifications"
          disabled
        >
          <Bell className="h-4 w-4" aria-hidden />
        </Button>

        {/* User chip */}
        {(displayName || username) && (
          <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full bg-emerald-500/5 border border-emerald-500/15">
            <div className="h-6 w-6 rounded-full bg-emerald-500/15 flex items-center justify-center">
              <Stethoscope className="h-3.5 w-3.5 text-emerald-600" aria-hidden />
            </div>
            <div className="flex flex-col leading-tight">
              <span className="text-xs font-semibold text-foreground">
                {displayName ?? username}
              </span>
              {username && (
                <span className="text-[10px] text-muted-foreground">@{username}</span>
              )}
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
          {t.staffLogin.signOut}
        </Button>
      </div>
    </header>
  );
}
