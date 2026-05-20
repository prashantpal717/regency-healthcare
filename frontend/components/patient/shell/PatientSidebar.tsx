"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, Activity, Pill, FileText, TestTube2,
  Calendar, Receipt, Bell, User, ChevronRight, LogOut,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { LogoMark } from "@/components/ui/LogoMark";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/portal",               icon: LayoutDashboard, key: "dashboard",     exact: true },
  { href: "/portal/vitals",        icon: Activity,        key: "vitals"               },
  { href: "/portal/medications",   icon: Pill,            key: "medications"          },
  { href: "/portal/prescriptions", icon: FileText,        key: "prescriptions"        },
  { href: "/portal/reports",       icon: TestTube2,       key: "labReports"           },
  { href: "/portal/appointments",  icon: Calendar,        key: "appointments"         },
  { href: "/portal/billing",       icon: Receipt,         key: "billing"              },
  { href: "/portal/notifications", icon: Bell,            key: "notifications"        },
  { href: "/portal/profile",       icon: User,            key: "profile"              },
] as const;

type NavKey = typeof NAV[number]["key"];

export function PatientSidebar() {
  const { t } = useI18n();
  const pathname  = usePathname();
  const clearAuth = useAppStore((s) => s.clearAuth);
  const displayName = useAppStore((s) => s.displayName);
  const mobile      = useAppStore((s) => s.mobile);

  return (
    <aside
      aria-label="Patient portal navigation"
      className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden"
    >
      {/* Brand */}
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <LogoMark size="sm" />
          <div className="min-w-0">
            <p className="text-sm font-bold tracking-tight leading-tight">
              <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
              <span className="text-blue-600">HEALTH</span>
            </p>
            <p className="text-[9px] text-muted-foreground tracking-wider uppercase">
              Patient Portal
            </p>
          </div>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-3 space-y-0.5" aria-label="Portal navigation">
        {NAV.map((item) => {
          const { href, icon: Icon, key } = item;
          const isActive = ("exact" in item && item.exact) ? pathname === href : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "group flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors",
                isActive
                  ? "bg-blue-500/10 text-blue-700"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1">{t.portal[key as NavKey]}</span>
              {isActive && <ChevronRight className="h-3.5 w-3.5 text-blue-600" aria-hidden />}
            </Link>
          );
        })}
      </nav>

      {/* Patient info + logout */}
      <div className="p-3 border-t space-y-1.5">
        {(displayName || mobile) && (
          <div className="px-3 py-2 rounded-md bg-muted/50">
            <p className="text-xs font-medium truncate">{displayName ?? "Patient"}</p>
            {mobile && (
              <p className="text-[11px] text-muted-foreground">+91 {mobile}</p>
            )}
          </div>
        )}
        <Button
          variant="ghost"
          className="w-full justify-start gap-3 text-muted-foreground hover:text-destructive text-sm h-9"
          onClick={clearAuth}
        >
          <LogOut className="h-4 w-4" aria-hidden />
          {t.nav.logout}
        </Button>
      </div>
    </aside>
  );
}
