"use client";

/**
 * Front Desk portal shell layout (M19.10).
 *
 * Chrome for the entire `(frontdesk)` route group — now a thin composition
 * of the unified `StaffShell` (violet accent, nav tree from
 * `lib/staff/registry.ts`):
 *   1. FrontDeskGuard — redirects to /staff-login?portal=frontdesk unless
 *      authorised (front_desk / admin).
 *   2. FrontDeskHospitalProvider — single-hospital scope for all queries.
 *   3. StaffShell — dark rail, topbar, command palette, mobile drawer. The
 *      hospital picker rides in the topbar's `contextSlot` (inside the
 *      provider, so it can read/write the active hospital).
 */

import type { ReactNode } from "react";
import { Building2 } from "lucide-react";

import { FrontDeskGuard } from "@/components/layout/FrontDeskGuard";
import { StaffShell } from "@/components/staff/shell/StaffShell";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  FrontDeskHospitalProvider, useFrontDeskHospital,
} from "@/lib/frontdesk/hospital-context";

/** Hospital scope picker — the front desk works one branch at a time. */
function HospitalSelector() {
  const { t } = useI18n();
  const { hospitals, hospitalId, setHospitalId } = useFrontDeskHospital();
  if (hospitals.length === 0) return null;
  return (
    <div className="flex items-center gap-1.5 rounded-full border border-violet-500/20 bg-violet-500/5 pl-3 pr-1 py-1 shrink-0">
      <Building2 className="h-3.5 w-3.5 text-violet-600 shrink-0" aria-hidden />
      <select
        aria-label={t.frontDesk.hospital}
        value={hospitalId ?? ""}
        onChange={(e) => setHospitalId(e.target.value)}
        className="bg-transparent text-xs font-medium text-foreground focus:outline-none cursor-pointer max-w-[10rem] truncate"
      >
        {hospitals.map((h) => (
          <option key={h.id} value={h.id}>{h.name}</option>
        ))}
      </select>
    </div>
  );
}

export default function FrontDeskShellLayout({ children }: { children: ReactNode }) {
  return (
    <FrontDeskGuard>
      <FrontDeskHospitalProvider>
        <StaffShell portalId="frontdesk" contextSlot={<HospitalSelector />}>
          {children}
        </StaffShell>
      </FrontDeskHospitalProvider>
    </FrontDeskGuard>
  );
}
