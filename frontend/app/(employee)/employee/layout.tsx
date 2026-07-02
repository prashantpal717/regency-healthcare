"use client";

/**
 * Employee Self-Service (ESS) portal shell (HR programme).
 *
 * Chrome for the entire `(employee)` route group — now a thin composition
 * of the unified `StaffShell` (blue accent, nav tree + locked future
 * modules from `lib/staff/registry.ts`):
 *   1. EmployeeGuard — redirects to /staff-login?portal=employee unless the
 *      caller is employee / hr_manager / payroll_admin / admin.
 *   2. StaffShell — dark rail, topbar, command palette, mobile drawer.
 *      The ESS notification bell slots into the topbar.
 *
 * Unshipped modules (licences, roster) stay visible-but-locked via
 * `ready: false` in the registry — flip them there as each phase lands.
 */

import type { ReactNode } from "react";

import { EmployeeGuard } from "@/components/layout/EmployeeGuard";
import { EmployeeNotificationBell } from "@/components/layout/EmployeeNotificationBell";
import { StaffShell } from "@/components/staff/shell/StaffShell";

export default function EmployeeShellLayout({ children }: { children: ReactNode }) {
  return (
    <EmployeeGuard>
      <StaffShell portalId="employee" bell={<EmployeeNotificationBell />}>
        {children}
      </StaffShell>
    </EmployeeGuard>
  );
}
