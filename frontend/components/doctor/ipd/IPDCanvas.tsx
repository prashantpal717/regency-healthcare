/**
 * IPD canvas — admission detail workspace at `/doctor/ipd/[admissionId]`.
 *
 * Reuses the patient-canvas vocabulary (vitals + medications + notes) but
 * scoped to a single admission. Three tabs:
 *
 *   - **Overview**    — admission header, vitals table, current meds.
 *   - **Notes**       — progress notes for this admission; the `NoteCard`
 *                       component is reused from the OPD notes feature.
 *   - **Discharge**   — `DischargePanel` (Phase 4 AI flow); only enabled
 *                       while the admission status is ADMITTED.
 *
 * Once the patient is discharged, the panel transitions to a read-only
 * summary card and the tab strip surfaces the discharge timestamp.
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, BedDouble, CalendarClock, ClipboardList, FileText, LogOut, Stethoscope,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { ipdApi, ipdPortalApi, type ApiError } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";
import { formatDate, formatDateTime } from "@/lib/utils/format";
import { VitalsTable } from "@/components/doctor/canvas/VitalsTable";
import { MedicationsList } from "@/components/doctor/canvas/MedicationsList";
import { NoteCard } from "@/components/doctor/notes/NoteCard";
import { NoteAmendModal } from "@/components/doctor/notes/NoteAmendModal";
import type { ClinicalNote } from "@/lib/api";
import { DischargePanel } from "./DischargePanel";

interface IPDCanvasProps {
  admissionId: string;
}

type TabKey = "overview" | "notes" | "discharge";

export function IPDCanvas({ admissionId }: IPDCanvasProps) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [tab, setTab] = useState<TabKey>("overview");
  const [amending, setAmending] = useState<ClinicalNote | null>(null);
  const [edd, setEdd] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["doctor", "ipd", admissionId],
    queryFn: () => ipdApi.get(admissionId),
    refetchInterval: 60_000,
  });

  const setEddMutation = useMutation({
    mutationFn: () => ipdPortalApi.setEdd(admissionId, new Date(edd).toISOString()),
    onSuccess: () => {
      toast({ title: t.doctor.ipd.eddSaved });
      qc.invalidateQueries({ queryKey: ["doctor", "ipd", admissionId] });
    },
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-32 rounded-xl" />
        <Skeleton className="h-10 w-72 rounded-full" />
        <Skeleton className="h-72 rounded-xl" />
      </div>
    );
  }

  const a = data;
  const isDischarged = a.status === "DISCHARGED";

  return (
    <div className="space-y-5">
      {/* Back link */}
      <Link
        href="/doctor/ipd"
        className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-emerald-700 transition-colors"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
        {t.doctor.ipd.backToList}
      </Link>

      {/* Patient banner */}
      <Card>
        <CardContent className="p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <h2 className="text-lg sm:text-xl font-bold tracking-tight">
                  {a.patient_name}
                </h2>
                <span className="text-xs text-muted-foreground">
                  {a.patient_age}y · {a.patient_gender === "M" ? "Male" : a.patient_gender === "F" ? "Female" : "Other"}
                </span>
              </div>
              <p className="text-sm mt-2">
                <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground mr-1.5">
                  {t.doctor.ipd.diagnosis}
                </span>
                {a.admission_diagnosis}
              </p>
            </div>

            <div className="flex flex-col items-end gap-1">
              <span className="inline-flex items-center gap-1.5 rounded-full border bg-muted/50 px-2.5 py-1 text-xs font-semibold">
                <BedDouble className="h-3.5 w-3.5 text-primary" aria-hidden />
                {a.ward} · {a.bed_number}
              </span>
              <span className="text-[11px] text-muted-foreground tabular-nums inline-flex items-center gap-1">
                <CalendarClock className="h-3 w-3" aria-hidden />
                {t.doctor.ipd.admittedOn} {formatDate(a.admitted_at)}
              </span>
              {isDischarged && a.discharged_at && (
                <Badge variant="secondary" className="text-[10px]">
                  {t.doctor.ipd.patientDischarged.replace(
                    "{date}",
                    formatDateTime(a.discharged_at)
                  )}
                </Badge>
              )}
            </div>
          </div>

          {!isDischarged && (
            <div className="mt-3 flex items-end gap-2 border-t pt-3">
              <div>
                <label className="text-xs font-medium text-muted-foreground">
                  {t.doctor.ipd.setEdd}
                </label>
                <Input
                  type="date"
                  value={edd}
                  onChange={(e) => setEdd(e.target.value)}
                  className="h-8 w-40"
                />
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!edd || setEddMutation.isPending}
                onClick={() => setEddMutation.mutate()}
              >
                {setEddMutation.isPending ? t.doctor.ipd.savingEdd : t.doctor.ipd.saveEdd}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="IPD admission sections"
        className="inline-flex gap-1 rounded-full border bg-muted/40 p-1 shadow-sm overflow-x-auto max-w-full"
      >
        {(
          [
            { key: "overview",  icon: Stethoscope,    label: t.doctor.ipd.tabs.overview },
            { key: "notes",     icon: ClipboardList,  label: t.doctor.ipd.tabs.notes    },
            { key: "discharge", icon: LogOut,         label: t.doctor.ipd.tabs.discharge },
          ] as const
        ).map(({ key, icon: Icon, label }) => {
          const active = tab === key;
          return (
            <button
              key={key}
              role="tab"
              aria-selected={active}
              onClick={() => setTab(key)}
              className={cn(
                "px-3 sm:px-4 py-1.5 text-xs sm:text-sm font-medium rounded-full whitespace-nowrap transition-all inline-flex items-center gap-1.5",
                active
                  ? "bg-background text-emerald-700 shadow-sm border border-emerald-500/20"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden />
              {label}
            </button>
          );
        })}
      </div>

      {/* Tab body */}
      {tab === "overview" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <VitalsTable vitals={a.vitals} />
          <MedicationsList medications={a.medications} />
        </div>
      )}

      {tab === "notes" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold">{t.doctor.ipd.progressNotes}</h3>
          </div>
          {a.progress_notes.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-muted-foreground">
              <FileText className="h-10 w-10 opacity-30" aria-hidden />
              <p className="text-sm">{t.doctor.ipd.noProgressNotes}</p>
            </div>
          ) : (
            <div className="space-y-3">
              {a.progress_notes.map((n) => (
                <NoteCard key={n.id} note={n} onAmend={(note) => setAmending(note)} />
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "discharge" && <DischargePanel admission={a} />}

      <NoteAmendModal
        note={amending}
        open={amending !== null}
        onOpenChange={(o) => { if (!o) setAmending(null); }}
      />
    </div>
  );
}
