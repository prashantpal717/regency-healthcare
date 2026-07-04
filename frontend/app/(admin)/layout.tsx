"use client";

/**
 * Layout for the `(admin)` route group — Operations, Pharmacy, Billing,
 * HR, Inventory, Nurse, Grievances, Analytics, and the staff hub.
 *
 * Path-aware unified chrome: the first matching route prefix picks the
 * portal whose registry entry (accent + grouped nav) drives `StaffShell`.
 * This gives the admin sub-portals a persistent sidebar for the first
 * time — previously Inventory's 16 pages and HR's 18 pages could only be
 * reached back through their dashboards.
 *
 * Special cases:
 * - `/pharmacy/counter-display` renders bare — it is a full-screen
 *   waiting-area TV board and must carry no chrome.
 * - The hub (`/staff-portal`) and account pages fall through to the `hub`
 *   pseudo-portal → topbar-only chrome, no rail.
 *
 * Access control is unchanged: every page in this group keeps its own
 * `<AdminGuard allow={…}>`; the shell is presentation only.
 */

import { usePathname } from "next/navigation";

import { StaffShell } from "@/components/staff/shell/StaffShell";
import type { StaffPortalId } from "@/lib/staff/registry";

/** Route prefix → registry portal. First match wins. */
const SECTION_PORTALS: [prefix: string, portal: StaffPortalId][] = [
  ["/pharmacy", "pharmacy"],
  ["/billing", "billing"],
  ["/hr", "hr"],
  ["/inventory", "inventory"],
  ["/operations", "operations"],
  ["/nurse", "nurse"],
  ["/ipd", "ipd"],
  ["/admin/grievances", "grievance"],
  ["/analytics", "analytics"],
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  // Full-screen TV board — no header, no sidebar (see the page's docstring).
  if (pathname.startsWith("/pharmacy/counter-display")) {
    return <>{children}</>;
  }

  const match = SECTION_PORTALS.find(
    ([prefix]) => pathname === prefix || pathname.startsWith(prefix + "/"),
  );

  return <StaffShell portalId={match ? match[1] : "hub"}>{children}</StaffShell>;
}
