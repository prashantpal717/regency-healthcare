"use client";

/**
 * Ward/bed transfer — move an admitted patient to a different bed, with a
 * reason, writing a new `bed_assignments` ledger row (docs/ipd-portal-design.md §3.1).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { ipdPortalApi, type ApiError, type IpdBed } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { StaffPageHeader, EmptyState } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { BedBoard } from "@/components/ipd/BedBoard";
import { cn } from "@/lib/utils";

function TransfersPage() {
  const { t } = useI18n();
  const tr = t.ipd.transfers;
  const qc = useQueryClient();

  const [admissionId, setAdmissionId] = useState<string | null>(null);
  const [selectedBed, setSelectedBed] = useState<{ bed: IpdBed; wardName: string } | null>(null);
  const [reason, setReason] = useState("");

  const { data: admissions, isLoading } = useQuery({
    queryKey: ["ipd", "admissions", "admitted"],
    queryFn: () => ipdPortalApi.admissions({ status: "admitted" }),
  });

  const transfer = useMutation({
    mutationFn: () => {
      if (!admissionId || !selectedBed) throw new Error("incomplete");
      return ipdPortalApi.transfer(admissionId, { bed_id: selectedBed.bed.id, reason: reason.trim() || undefined });
    },
    onSuccess: () => {
      toast({ title: tr.success });
      qc.invalidateQueries({ queryKey: ["ipd"] });
      setAdmissionId(null);
      setSelectedBed(null);
      setReason("");
    },
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={tr.title} subtitle={tr.subtitle} accent="fuchsia" />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardContent className="p-4">
            <p className="mb-3 text-sm font-semibold">{tr.selectAdmission}</p>
            {isLoading && <Skeleton className="h-32 w-full" />}
            {!isLoading && (!admissions || admissions.length === 0) && (
              <EmptyState icon={ArrowLeftRight} title={t.ipd.admissions.noAdmissions} />
            )}
            <div className="max-h-80 space-y-1 overflow-y-auto">
              {admissions?.map((adm) => (
                <button
                  key={adm.id}
                  type="button"
                  onClick={() => setAdmissionId(adm.id)}
                  className={cn(
                    "flex w-full items-center justify-between rounded-md border p-2 text-left text-sm hover:bg-muted",
                    admissionId === adm.id && "border-fuchsia-500 bg-fuchsia-50",
                  )}
                >
                  <span>{adm.patient_name}</span>
                  <span className="text-xs text-muted-foreground">
                    {adm.ward_name} · {adm.bed_number}
                  </span>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="space-y-3 p-4">
            <p className="text-sm font-semibold">{tr.selectBed}</p>
            <BedBoard
              selectableStatuses={["vacant"]}
              selectedBedId={selectedBed?.bed.id}
              onSelectBed={(bed, wardName) => setSelectedBed({ bed, wardName })}
              className="max-h-64 overflow-y-auto"
            />
            <div>
              <label className="text-sm font-medium">{tr.reason}</label>
              <Textarea
                placeholder={tr.reasonPlaceholder}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={2}
              />
            </div>
            <Button
              disabled={!admissionId || !selectedBed || transfer.isPending}
              onClick={() => transfer.mutate()}
              className="w-full"
            >
              {transfer.isPending ? tr.submitting : tr.submit}
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["ipd_coordinator", "admin", "front_desk", "nurse"]} portal="ipd">
      <TransfersPage />
    </AdminGuard>
  );
}
