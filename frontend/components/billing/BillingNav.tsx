"use client";

/**
 * Shared top nav for the billing surface (Epic E4). Links the operational
 * pages (Dashboard / Bills / Day Close) and the catalogue Config page,
 * highlighting the active route. Rendered at the top of each billing page.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutDashboard, Receipt, CalendarCheck, Settings2, ShieldCheck } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

export function BillingNav() {
  const { t } = useI18n();
  const nav = t.billingPortal.nav;
  const pathname = usePathname();

  const items = [
    { href: "/billing/dashboard", label: nav.dashboard, icon: LayoutDashboard },
    { href: "/billing/accounts", label: nav.accounts, icon: Receipt },
    { href: "/billing/claims", label: nav.claims, icon: ShieldCheck },
    { href: "/billing/day-close", label: nav.dayClose, icon: CalendarCheck },
    { href: "/billing", label: nav.config, icon: Settings2 },
  ];

  return (
    <nav className="flex flex-wrap gap-1 border-b pb-2">
      {items.map(({ href, label, icon: Icon }) => {
        const active =
          href === "/billing" ? pathname === "/billing" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            className={cn(
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium transition-colors",
              active
                ? "bg-primary/10 text-primary"
                : "text-muted-foreground hover:text-foreground hover:bg-muted",
            )}
          >
            <Icon className="h-4 w-4" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
