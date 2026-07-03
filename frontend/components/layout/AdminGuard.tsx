"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAppStore } from "@/lib/store";
import type { StaffRole } from "@/lib/store";

const STAFF_ROLES: StaffRole[] = [
  "admin", "doctor", "pharmacist", "nurse", "front_desk",
  // Billing & Payments roles — needed so they reach the staff-portal hub.
  "finance", "billing_exec", "cashier",
  // Lab & Pathology roles (M19.11).
  "lab_technician", "pathologist",
  // Employee / HR & Workforce ERP roles (HR programme S0) — so they reach
  // the staff-portal hub and see the Employee Portal card.
  "employee", "hr_manager", "payroll_admin",
  // Blood Bank roles — so they reach the staff-portal hub and see the
  // Blood Bank card.
  "blood_bank_technician", "blood_bank_officer",
  // Inventory portal roles — so they reach the staff-portal hub and see
  // the Inventory card.
  "inventory_manager", "store_keeper", "procurement_officer",
  // AI Analytics platform — leadership chat.
  "leadership_analytics",
  // Aria-Voice Command Centre — voice-ops monitoring dashboard.
  "command_centre",
  // IPD portal (Phase 2) — admission desk, bed ops, discharge machine.
  "ipd_coordinator", "housekeeping",
];

interface AdminGuardProps {
  children: React.ReactNode;
  /** Optional list of roles that may access the page. Default: any staff. */
  allow?: StaffRole[];
  /** Slug used by /staff-login to brand the page (e.g. "operations"). */
  portal?: string;
}

/**
 * Client gate for staff-only routes.
 *
 * Renders nothing until the persisted Zustand store has hydrated, then either
 * renders children (when the user is staff with the right role) or fires
 * router.replace to /staff-login with the portal context preserved.
 *
 * Returning `null` during the check avoids the "blank loading screen above
 * the page" flash — the page only ever paints with its real content.
 */
export function AdminGuard({ children, allow = STAFF_ROLES, portal }: AdminGuardProps) {
  const router = useRouter();
  const pathname = usePathname();
  const role = useAppStore((s) => s.role);
  const token = useAppStore((s) => s.token);

  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);

  const isAllowed =
    !!token &&
    role !== null &&
    role !== "patient" &&
    (allow as string[]).includes(role);

  useEffect(() => {
    if (!hydrated || isAllowed) return;
    const next = encodeURIComponent(pathname || "/staff-portal");
    const reason = token ? "expired" : "auth";
    const portalParam = portal ? `&portal=${encodeURIComponent(portal)}` : "";
    router.replace(`/staff-login?next=${next}&reason=${reason}${portalParam}`);
  }, [hydrated, isAllowed, token, pathname, portal, router]);

  if (!hydrated || !isAllowed) {
    // No placeholder UI — keeps the page seamless until either children mount
    // or the router redirects to the login screen.
    return null;
  }

  return <>{children}</>;
}
