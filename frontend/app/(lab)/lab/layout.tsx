"use client";

/**
 * Lab & Pathology portal shell (L1-D).
 *
 * Chrome for the entire `(lab)` route group — now a thin composition of the
 * unified `StaffShell` (teal accent, worklist-grouped nav tree from
 * `lib/staff/registry.ts`):
 *   1. AdminGuard — gates on admin + the lab roles (technician /
 *      pathologist). The backend enforces roles on every endpoint; this
 *      guard is UX-level only.
 *   2. StaffShell — dark rail, topbar (with the shared language toggle the
 *      old lab header carried), command palette, mobile drawer.
 */

import type { ReactNode } from "react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { StaffShell } from "@/components/staff/shell/StaffShell";

export default function LabShellLayout({ children }: { children: ReactNode }) {
  return (
    <AdminGuard allow={["admin", "lab_technician", "pathologist"]} portal="lab">
      <StaffShell portalId="lab">{children}</StaffShell>
    </AdminGuard>
  );
}
