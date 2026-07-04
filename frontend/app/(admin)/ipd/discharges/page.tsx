"use client";

/**
 * Discharge desk — the Phase-2 one-shot discharge (routine/LAMA/transferred/
 * expired) with bed turnover. The full milestone checklist (clearances,
 * gate pass, AI discharge summary) is Phase 3 (docs/ipd-portal-design.md §7).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DoorOpen } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { ipdPortalApi, type ApiError } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { StaffPageHeader, EmptyState } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

function DischargesPage() {
  const { t } = useI18n();
  const dc = t.ipd.discharges;
  const qc = useQueryClient();

  const [admissionId, setAdmissionId] = useState<string | null>(null);
  const [dischargeType, setDischargeType] = useState("routine");
  const [freeBedTo, setFreeBedTo] = useState<"cleaning" | "vacant">("cleaning");
  const [notes, setNotes] = useState("");

  const { data: admissions, isLoading } = useQuery({
    queryKey: ["ipd", "admissions", "admitted"],
    queryFn: () => ipdPortalApi.admissions({ status: "admitted" }),
  });

  const discharge = useMutation({
    mutationFn: () => {
      if (!admissionId) throw new Error("no-admission");
      return ipdPortalApi.discharge(admissionId, {
        discharge_type: dischargeType,
        free_bed_to: freeBedTo,
        discharge_notes: notes.trim() || undefined,
      });
    },
    onSuccess: () => {
      toast({ title: dc.success });
      qc.invalidateQueries({ queryKey: ["ipd"] });
      setAdmissionId(null);
      setDischargeType("routine");
      setFreeBedTo("cleaning");
      setNotes("");
    },
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={dc.title} subtitle={dc.subtitle} accent="fuchsia" />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardContent className="p-4">
            <p className="mb-3 text-sm font-semibold">{t.ipd.transfers.selectAdmission}</p>
            {isLoading && <Skeleton className="h-32 w-full" />}
            {!isLoading && (!admissions || admissions.length === 0) && (
              <EmptyState icon={DoorOpen} title={t.ipd.admissions.noAdmissions} />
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
            <div>
              <label className="text-sm font-medium">{dc.dischargeType}</label>
              <Select value={dischargeType} onValueChange={setDischargeType}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(["routine", "lama", "transferred", "expired"] as const).map((v) => (
                    <SelectItem key={v} value={v}>{dc.dischargeTypeOptions[v]}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{dc.freeBedTo}</label>
              <Select value={freeBedTo} onValueChange={(v) => setFreeBedTo(v as "cleaning" | "vacant")}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(["cleaning", "vacant"] as const).map((v) => (
                    <SelectItem key={v} value={v}>{dc.freeBedToOptions[v]}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{dc.notes}</label>
              <Textarea
                placeholder={dc.notesPlaceholder}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={3}
              />
            </div>
            <Button disabled={!admissionId || discharge.isPending} onClick={() => discharge.mutate()} className="w-full">
              {discharge.isPending ? dc.submitting : dc.submit}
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
      <DischargesPage />
    </AdminGuard>
  );
}
