"use client";

/**
 * Layout chrome for the entire (doctor) route group.
 *
 * Now a thin delegate to the unified `StaffShell` (emerald accent, nav tree
 * from `lib/staff/registry.ts`) so the doctor portal shares one chrome —
 * rail, topbar, command palette, mobile drawer — with every staff surface.
 *
 * The doctor-specific piece that survives is the real-time
 * `NotificationBell` (Phase 5, 30 s polling), slotted into the topbar.
 * Route guarding stays in `app/(doctor)/layout.tsx` via `DoctorGuard`.
 */
import { StaffShell } from "@/components/staff/shell/StaffShell";
import { NotificationBell } from "./NotificationBell";

export function DoctorShell({ children }: { children: React.ReactNode }) {
  return (
    <StaffShell portalId="doctor" bell={<NotificationBell />}>
      {children}
    </StaffShell>
  );
}
