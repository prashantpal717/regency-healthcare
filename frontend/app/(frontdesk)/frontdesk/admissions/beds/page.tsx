"use client";

/**
 * FD4 — Read-only bed board scoped to the receptionist's hospital, so
 * walk-in/phone enquiries ("is a private room free?") don't need a call
 * to the ward (docs/ipd-portal-design.md §4.1).
 */

import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader } from "@/components/staff/kit";
import { BedBoard } from "@/components/ipd/BedBoard";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";

export default function BedAvailabilityPage() {
  const { t } = useI18n();
  const fd = t.frontDesk.admissions;
  const { hospitalId } = useFrontDeskHospital();

  return (
    <>
      <StaffPageHeader eyebrow={t.frontDesk.eyebrow} title={fd.bedsTitle} subtitle={fd.bedsSubtitle} accent="violet" />
      <BedBoard hospitalId={hospitalId ?? undefined} />
    </>
  );
}
