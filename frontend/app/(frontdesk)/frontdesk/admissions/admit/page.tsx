"use client";

/**
 * FD3 — Admit wizard entry point. Same shared `AdmitWizard` component the
 * IPD portal uses (D5: "shared AdmitWizard used by IPD coordinators and
 * Front Desk"), scoped to the receptionist's active hospital.
 */

import { UserPlus } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader } from "@/components/staff/kit";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { AdmitWizard } from "@/components/ipd/AdmitWizard";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";

export default function AdmitPage() {
  const { t } = useI18n();
  const fd = t.frontDesk.admissions;
  const { hospitalId } = useFrontDeskHospital();

  return (
    <>
      <StaffPageHeader eyebrow={t.frontDesk.eyebrow} title={fd.admitTitle} subtitle={fd.admitSubtitle} accent="violet" />
      <Card>
        <CardContent className="flex flex-col items-center gap-4 p-10 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-violet-500/10 text-violet-600">
            <UserPlus className="h-6 w-6" aria-hidden />
          </span>
          <AdmitWizard
            hospitalId={hospitalId ?? undefined}
            trigger={<Button size="lg"><UserPlus className="mr-1.5 h-4 w-4" />{fd.startAdmit}</Button>}
          />
        </CardContent>
      </Card>
    </>
  );
}
