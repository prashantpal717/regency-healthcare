/**
 * Patient-portal sidebar — rendered by `app/(portal)/layout.tsx`.
 *
 * Provides the left-rail navigation for every authenticated patient page:
 *   - Dashboard / Vitals / Medications / Prescriptions / Lab Reports /
 *     Appointments / Billing / Notifications / Profile.
 *
 * The active link is detected from the current pathname (exact match for
 * the dashboard root, prefix match for nested routes). A "Logout" button
 * at the bottom clears the Zustand auth store; redirect to the public
 * login page is handled by the parent layout's `useRequireAuth` hook
 * reacting to the cleared token.
 */

"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, Activity, Pill, FileText, Calendar,
  User, LogOut, TestTube2, Receipt, Bell,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/ui/LogoMark";

const PORTAL_LINKS = [
  { href: "/portal", icon: LayoutDashboard, key: "dashboard" as const, exact: true },
  { href: "/portal/vitals", icon: Activity, key: "vitals" as const },
  { href: "/portal/medications", icon: Pill, key: "medications" as const },
  { href: "/portal/prescriptions", icon: FileText, key: "prescriptions" as const },
  { href: "/portal/reports", icon: TestTube2, key: "labReports" as const },
  { href: "/portal/appointments", icon: Calendar, key: "appointments" as const },
  { href: "/portal/billing", icon: Receipt, key: "billing" as const },
  { href: "/portal/notifications", icon: Bell, key: "notifications" as const },
  { href: "/portal/profile", icon: User, key: "profile" as const },
];

export function PortalSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();
  const clearAuth = useAppStore((s) => s.clearAuth);
  const mobile = useAppStore((s) => s.mobile);

  return (
    <aside className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-[calc(100vh-4rem)] sticky top-16">
      {/* Patient info */}
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <p className="text-sm font-medium truncate">{t.portal.dashboard}</p>
            {mobile && (
              <p className="text-xs text-muted-foreground truncate">+91 {mobile}</p>
            )}
          </div>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-3 space-y-0.5" aria-label="Portal navigation">
        {PORTAL_LINKS.map(({ href, icon: Icon, key, exact }) => {
          const isActive = exact ? pathname === href : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors",
                isActive
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
              )}
              aria-current={isActive ? "page" : undefined}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              {t.portal[key]}
            </Link>
          );
        })}
      </nav>

      {/* Logout */}
      <div className="p-3 border-t">
        <Button
          variant="ghost"
          className="w-full justify-start gap-3 text-muted-foreground hover:text-destructive"
          onClick={clearAuth}
        >
          <LogOut className="h-4 w-4" aria-hidden />
          {t.nav.logout}
        </Button>
      </div>
    </aside>
  );
}
