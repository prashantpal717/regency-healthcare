"use client";

/**
 * FD5 — Discharge & gate pass. Phase 2 shows recently discharged patients
 * for this hospital with a print action; the full milestone-driven
 * discharge machine (billing-clearance gating, `gate_pass_no`) is Phase 3
 * (docs/ipd-portal-design.md §3.3 `discharge_workflows`, §7).
 */

import { useQuery } from "@tanstack/react-query";
import { DoorOpen, Printer } from "lucide-react";

import { ipdPortalApi } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader, EmptyState } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";

export default function DischargeGatePassPage() {
  const { t } = useI18n();
  const fd = t.frontDesk.admissions;
  const { hospitalId } = useFrontDeskHospital();

  const { data: discharged, isLoading } = useQuery({
    queryKey: ["frontdesk", "admissions", "discharged", hospitalId],
    queryFn: () => ipdPortalApi.admissions({ status: "discharged", hospital_id: hospitalId ?? undefined }),
    enabled: !!hospitalId,
  });

  return (
    <>
      <StaffPageHeader eyebrow={t.frontDesk.eyebrow} title={fd.dischargeTitle} subtitle={fd.dischargeSubtitle} accent="violet" />

      {isLoading && <div className="space-y-2">{[0, 1].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>}
      {!isLoading && (!discharged || discharged.length === 0) && (
        <EmptyState icon={DoorOpen} title={fd.noPending} />
      )}
      <div className="space-y-2">
        {discharged?.slice(0, 20).map((adm) => (
          <Card key={adm.id}>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="text-sm font-medium">
                  {adm.patient_name}{" "}
                  <span className="font-normal text-muted-foreground">{adm.admission_no ?? ""}</span>
                </p>
                <p className="text-xs text-muted-foreground">
                  {adm.ward_name ?? "—"} · {adm.discharge_type ?? "—"}
                </p>
              </div>
              <Button size="sm" variant="outline" onClick={() => window.print()}>
                <Printer className="mr-1.5 h-4 w-4" />
                {fd.printGatePass}
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}
