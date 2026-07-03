"use client";

/**
 * Live ward/bed board (docs/ipd-portal-design.md §3.1 "Bed board").
 */

import { AdminGuard } from "@/components/layout/AdminGuard";
import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader } from "@/components/staff/kit";
import { BedBoard } from "@/components/ipd/BedBoard";

function BedsPage() {
  const { t } = useI18n();
  const b = t.ipd.beds;

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={b.title} subtitle={b.subtitle} accent="fuchsia" />
      <BedBoard />
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["ipd_coordinator", "admin", "front_desk", "nurse"]} portal="ipd">
      <BedsPage />
    </AdminGuard>
  );
}
