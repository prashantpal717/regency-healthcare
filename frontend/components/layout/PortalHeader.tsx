/**
 * Shared portal header for staff-facing pages (Operations, Co-Pilot,
 * Pharmacy, Grievance, Staff Hub).
 *
 * Used by every page inside the `(admin)` route group to provide:
 *   - A "← Staff Portal" back-link (hidden via `hideBackLink` when the
 *     page IS the hub itself).
 *   - A signed-in user chip (display name + @username + role label) with
 *     a portal-specific icon (`PORTAL_ICONS`).
 *   - A Sign Out button that clears the auth store and redirects to
 *     `/staff-login`.
 *
 * Selecting the right icon is done via the `portal` prop key (one of
 * `"operations" | "copilot" | "pharmacy" | "grievance" | "hub"`).
 */

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, LogOut, Shield, Stethoscope, Pill, MessageSquareWarning, BarChart3, HeartPulse } from "lucide-react";

import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const PORTAL_ICONS = {
  operations: BarChart3,
  copilot: Stethoscope,
  pharmacy: Pill,
  grievance: MessageSquareWarning,
  nurse: HeartPulse,
  hub: Shield,
} as const;

export type PortalKey = keyof typeof PORTAL_ICONS;

interface PortalHeaderProps {
  portal: PortalKey;
  /** Hide the "Back to Staff Portal" link (e.g. when rendering the hub itself). */
  hideBackLink?: boolean;
}

/**
 * Slim header rendered at the top of every staff portal.
 *
 *  ┌──────────────────────────────────────────────────────────────────────┐
 *  │ ←  Staff Portal     [icon]  Hospital Administrator @admin   Sign Out │
 *  └──────────────────────────────────────────────────────────────────────┘
 *
 * Replaces the old shared AdminSidebar so each portal feels like its own page.
 */
export function PortalHeader({ portal, hideBackLink = false }: PortalHeaderProps) {
  const { t } = useI18n();
  const router = useRouter();
  const Icon = PORTAL_ICONS[portal];

  const clearAuth = useAppStore((s) => s.clearAuth);
  const displayName = useAppStore((s) => s.displayName);
  const username = useAppStore((s) => s.username);
  const role = useAppStore((s) => s.role);

  function handleSignOut() {
    clearAuth();
    router.replace("/staff-login");
  }

  const roleLabel =
    role === "admin"      ? "Administrator" :
    role === "doctor"     ? "Clinician"      :
    role === "pharmacist" ? "Pharmacy Staff" :
    role === "nurse"      ? "Nursing Staff"  : "";

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 pb-5 mb-6 border-b">
      {/* Back link */}
      {!hideBackLink ? (
        <Link
          href="/staff-portal"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-primary transition-colors"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden />
          {t.staffLogin.backToHub}
        </Link>
      ) : (
        <div className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground">
          <Icon className="h-4 w-4 text-primary" aria-hidden />
          <span>Staff Portal</span>
        </div>
      )}

      <div className="flex items-center gap-3">
        {(displayName || username) && (
          <div className={cn(
            "hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full",
            "bg-primary/5 border border-primary/15"
          )}>
            <div className="h-6 w-6 rounded-full bg-primary/15 flex items-center justify-center">
              <Icon className="h-3.5 w-3.5 text-primary" aria-hidden />
            </div>
            <div className="flex flex-col leading-tight">
              <span className="text-xs font-semibold text-foreground">
                {displayName ?? username}
              </span>
              <span className="text-[10px] text-muted-foreground">
                {username ? `@${username}` : ""}{username && roleLabel ? " · " : ""}{roleLabel}
              </span>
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
    </div>
  );
}
