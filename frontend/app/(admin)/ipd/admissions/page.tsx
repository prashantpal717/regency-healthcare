"use client";

/**
 * Admissions desk — the pre-admission request queue plus the live admitted
 * census, and the entry point for the shared AdmitWizard (docs/ipd-portal-design.md §3.1).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardPlus, UserPlus } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { ipdPortalApi, type ApiError, type IpdAdmissionRequest } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { StaffPageHeader, StatusPill, EmptyState, type StatusTone } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdmitWizard } from "@/components/ipd/AdmitWizard";

const REQUEST_TONE: Record<string, StatusTone> = {
  requested: "warning",
  approved: "info",
  admitted: "positive",
  cancelled: "neutral",
  expired: "neutral",
};

const ADMISSION_TONE: Record<string, StatusTone> = {
  admitted: "positive",
  discharged: "neutral",
  cancelled: "critical",
};

function RequestCard({ req }: { req: IpdAdmissionRequest }) {
  const { t } = useI18n();
  const a = t.ipd.admissions;
  const qc = useQueryClient();

  const decide = useMutation({
    mutationFn: (decision: "approved" | "cancelled") =>
      ipdPortalApi.decideAdmissionRequest(req.id, decision),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ipd", "admission-requests"] }),
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  return (
    <Card>
      <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
        <div>
          <p className="text-sm font-medium">{req.patient_name}</p>
          <p className="text-xs text-muted-foreground">
            {req.doctor_name ?? "—"} · {req.provisional_diagnosis ?? "—"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusPill tone={REQUEST_TONE[req.status] ?? "neutral"}>
            {a.requestStatus[req.status as keyof typeof a.requestStatus] ?? req.status}
          </StatusPill>
          <StatusPill tone={req.urgency === "emergency" ? "critical" : req.urgency === "urgent" ? "warning" : "neutral"}>
            {a.urgency[req.urgency as keyof typeof a.urgency] ?? req.urgency}
          </StatusPill>
        </div>
        {req.status === "requested" && (
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => decide.mutate("cancelled")} disabled={decide.isPending}>
              {a.cancel}
            </Button>
            <Button size="sm" variant="outline" onClick={() => decide.mutate("approved")} disabled={decide.isPending}>
              {a.approve}
            </Button>
            <AdmitWizard
              admissionRequestId={req.id}
              prefillPatientId={req.patient_id}
              prefillPatientName={req.patient_name}
              trigger={<Button size="sm">{a.admit}</Button>}
            />
          </div>
        )}
        {req.status === "approved" && (
          <AdmitWizard
            admissionRequestId={req.id}
            prefillPatientId={req.patient_id}
            prefillPatientName={req.patient_name}
            trigger={<Button size="sm">{a.admit}</Button>}
          />
        )}
      </CardContent>
    </Card>
  );
}

function AdmissionsPage() {
  const { t } = useI18n();
  const a = t.ipd.admissions;
  const [tab, setTab] = useState<"requests" | "admitted">("requests");

  const { data: requests, isLoading: loadingRequests } = useQuery({
    queryKey: ["ipd", "admission-requests"],
    queryFn: () => ipdPortalApi.admissionRequests(),
    enabled: tab === "requests",
    refetchInterval: 15_000,
  });

  const { data: admissions, isLoading: loadingAdmissions } = useQuery({
    queryKey: ["ipd", "admissions", "admitted"],
    queryFn: () => ipdPortalApi.admissions({ status: "admitted" }),
    enabled: tab === "admitted",
  });

  return (
    <>
      <StaffPageHeader
        eyebrow={t.ipd.eyebrow}
        title={a.title}
        subtitle={a.subtitle}
        accent="fuchsia"
        actions={
          <AdmitWizard trigger={<Button><UserPlus className="mr-1.5 h-4 w-4" />{a.admitPatient}</Button>} />
        }
      />

      <div className="mb-4 flex gap-2">
        <Button variant={tab === "requests" ? "default" : "outline"} size="sm" onClick={() => setTab("requests")}>
          {a.requestsTab}
        </Button>
        <Button variant={tab === "admitted" ? "default" : "outline"} size="sm" onClick={() => setTab("admitted")}>
          {a.admittedTab}
        </Button>
      </div>

      {tab === "requests" && (
        <div className="space-y-2">
          {loadingRequests && [0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}
          {!loadingRequests && (!requests || requests.length === 0) && (
            <EmptyState icon={ClipboardPlus} title={a.noRequests} />
          )}
          {requests?.map((r) => <RequestCard key={r.id} req={r} />)}
        </div>
      )}

      {tab === "admitted" && (
        <div className="space-y-2">
          {loadingAdmissions && [0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}
          {!loadingAdmissions && (!admissions || admissions.length === 0) && (
            <EmptyState icon={ClipboardPlus} title={a.noAdmissions} />
          )}
          {admissions?.map((adm) => (
            <Card key={adm.id}>
              <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div>
                  <p className="text-sm font-medium">
                    {adm.patient_name}{" "}
                    <span className="font-normal text-muted-foreground">{adm.admission_no ?? ""}</span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {adm.ward_name ?? "—"} · {adm.bed_number ?? "—"} · {adm.doctor_name ?? "—"}
                  </p>
                </div>
                <StatusPill tone={ADMISSION_TONE[adm.status] ?? "neutral"}>
                  {a.admissionStatus[adm.status as keyof typeof a.admissionStatus] ?? adm.status}
                </StatusPill>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["ipd_coordinator", "admin", "front_desk", "nurse"]} portal="ipd">
      <AdmissionsPage />
    </AdminGuard>
  );
}
