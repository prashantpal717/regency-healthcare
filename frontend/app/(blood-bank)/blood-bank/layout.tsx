"use client";

/**
 * Blood Bank portal shell (Phase 1).
 *
 * Chrome for the entire `(blood-bank)` route group — now a thin composition
 * of the unified `StaffShell` (rose accent — the universal blood cue — with
 * the donor/bank nav tree from `lib/staff/registry.ts`):
 *   1. AdminGuard — gates on admin + the two blood-bank roles. Backend
 *      endpoints enforce roles server-side; this guard is UX-level only.
 *   2. StaffShell — dark rail, topbar, command palette, mobile drawer.
 */

import type { ReactNode } from "react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { StaffShell } from "@/components/staff/shell/StaffShell";

export default function BloodBankShellLayout({ children }: { children: ReactNode }) {
  return (
    <AdminGuard
      allow={["admin", "blood_bank_technician", "blood_bank_officer"]}
      portal="blood-bank"
    >
      <StaffShell portalId="bloodBank">{children}</StaffShell>
    </AdminGuard>
  );
}
