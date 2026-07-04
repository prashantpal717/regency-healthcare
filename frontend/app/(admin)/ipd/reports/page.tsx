"use client";

/**
 * Reports placeholder — detailed census/ALOS/LAMA/turnover-TAT trend
 * reports land in Phase 3 (docs/ipd-portal-design.md §3.1 "Reports").
 * The command-centre KPI row already covers today's operational view.
 */

import { BarChart3 } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader, EmptyState } from "@/components/staff/kit";

function ReportsPage() {
  const { t } = useI18n();
  const r = t.ipd.reports;

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={r.title} subtitle={r.subtitle} accent="fuchsia" />
      <EmptyState icon={BarChart3} title={r.comingSoon} />
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["ipd_coordinator", "admin"]} portal="ipd">
      <ReportsPage />
    </AdminGuard>
  );
}
