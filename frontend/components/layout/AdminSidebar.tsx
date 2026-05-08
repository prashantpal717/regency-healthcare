"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3, Stethoscope, MessageSquareWarning,
  LogOut, Shield,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

const ADMIN_LINKS = [
  { href: "/operations", icon: BarChart3, labelFn: (t: ReturnType<typeof useI18n>["t"]) => t.operations.title },
  { href: "/copilot", icon: Stethoscope, labelFn: (t: ReturnType<typeof useI18n>["t"]) => t.copilot.title },
  { href: "/admin/grievances", icon: MessageSquareWarning, labelFn: (t: ReturnType<typeof useI18n>["t"]) => t.grievance.title },
];

export function AdminSidebar() {
  const { t } = useI18n();
  const pathname = usePathname();
  const clearAuth = useAppStore((s) => s.clearAuth);

  return (
    <aside className="w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-[calc(100vh-4rem)] sticky top-16">
      {/* Header */}
      <div className="p-4 border-b">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-full bg-primary/10 flex items-center justify-center">
            <Shield className="h-5 w-5 text-primary" aria-hidden />
          </div>
          <div>
            <p className="text-sm font-medium">{t.nav.admin}</p>
            <p className="text-xs text-muted-foreground">Operations Center</p>
          </div>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-3 space-y-0.5" aria-label="Admin navigation">
        {ADMIN_LINKS.map(({ href, icon: Icon, labelFn }) => {
          const isActive = pathname === href || pathname.startsWith(href + "/");
          const label = labelFn(t);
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
              {label}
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
