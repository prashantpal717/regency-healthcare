"use client";

/**
 * FD2 — Admission-request queue (docs/ipd-portal-design.md §4.1). Mirrors
 * the IPD-portal queue; Front Desk can start the shared AdmitWizard
 * directly from a request.
 */

import { useQuery } from "@tanstack/react-query";
import { ClipboardPlus } from "lucide-react";

import { ipdPortalApi } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader, EmptyState, StatusPill, type StatusTone } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdmitWizard } from "@/components/ipd/AdmitWizard";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";

const REQUEST_TONE: Record<string, StatusTone> = {
  requested: "warning",
  approved: "info",
  admitted: "positive",
  cancelled: "neutral",
  expired: "neutral",
};

export default function AdmissionRequestsPage() {
  const { t } = useI18n();
  const fd = t.frontDesk.admissions;
  const { hospitalId } = useFrontDeskHospital();

  const { data: requests, isLoading } = useQuery({
    queryKey: ["frontdesk", "admission-requests", "requested"],
    queryFn: () => ipdPortalApi.admissionRequests("requested"),
    refetchInterval: 15_000,
  });

  return (
    <>
      <StaffPageHeader eyebrow={t.frontDesk.eyebrow} title={fd.requestsTitle} subtitle={fd.requestsSubtitle} accent="violet" />

      {isLoading && <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>}
      {!isLoading && (!requests || requests.length === 0) && (
        <EmptyState icon={ClipboardPlus} title={t.ipd.admissions.noRequests} />
      )}
      <div className="space-y-2">
        {requests?.map((req) => (
          <Card key={req.id}>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="text-sm font-medium">{req.patient_name}</p>
                <p className="text-xs text-muted-foreground">
                  {req.doctor_name ?? "—"} · {req.provisional_diagnosis ?? "—"}
                </p>
              </div>
              <StatusPill tone={REQUEST_TONE[req.status] ?? "neutral"}>
                {t.ipd.admissions.requestStatus[req.status as keyof typeof t.ipd.admissions.requestStatus] ?? req.status}
              </StatusPill>
              <div className="flex gap-2">
                <Button size="sm" variant="outline">{fd.contactWard}</Button>
                <AdmitWizard
                  hospitalId={hospitalId ?? undefined}
                  admissionRequestId={req.id}
                  prefillPatientId={req.patient_id}
                  prefillPatientName={req.patient_name}
                  trigger={<Button size="sm">{fd.startAdmit}</Button>}
                />
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}
