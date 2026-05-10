"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, Plus, FileSignature, CalendarClock, Pill } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { prescriptionsApi, type Prescription } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime } from "@/lib/utils/format";
import { cn } from "@/lib/utils";
import { PrescriptionBuilder } from "./PrescriptionBuilder";
import { PrescriptionPDFButton } from "./PrescriptionPDFButton";

interface PrescriptionsTabProps {
  patientId: string;
  patientName: string;
}

export function PrescriptionsTab({ patientId, patientName }: PrescriptionsTabProps) {
  const { t } = useI18n();
  const [building, setBuilding] = useState(false);

  const { data: prescriptions, isLoading } = useQuery({
    queryKey: ["doctor", "prescriptions", patientId],
    queryFn: () => prescriptionsApi.listForPatient(patientId),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{t.doctor.prescription.title}</h2>
        {!building && (
          <Button
            onClick={() => setBuilding(true)}
            className="bg-emerald-600 hover:bg-emerald-700"
          >
            <Plus className="h-4 w-4 mr-1.5" aria-hidden />
            {t.doctor.prescription.newRx}
          </Button>
        )}
      </div>

      {building && (
        <PrescriptionBuilder
          patientId={patientId}
          patientName={patientName}
          onCancel={() => setBuilding(false)}
          onSigned={() => setBuilding(false)}
        />
      )}

      {isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-32 rounded-xl" />
          <Skeleton className="h-32 rounded-xl" />
        </div>
      ) : !prescriptions || prescriptions.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-muted-foreground">
          <FileText className="h-10 w-10 opacity-30" aria-hidden />
          <p className="text-sm">{t.doctor.prescription.empty}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {prescriptions.map((rx) => (
            <PrescriptionCard key={rx.id} rx={rx} />
          ))}
        </div>
      )}
    </div>
  );
}

function PrescriptionCard({ rx }: { rx: Prescription }) {
  const { t } = useI18n();
  const isSigned = rx.status === "SIGNED";
  return (
    <Card className={cn("transition-shadow hover:shadow-sm", !isSigned && "ring-1 ring-amber-300")}>
      <CardContent className="p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={isSigned ? "success" : "warning"} className="text-[10px]">
                {isSigned ? t.doctor.prescription.signed : t.doctor.notes.draftBadge}
              </Badge>
              <span className="text-[11px] text-muted-foreground inline-flex items-center gap-1">
                <CalendarClock className="h-3 w-3" aria-hidden />
                {formatDateTime(rx.signed_at ?? rx.created_at)}
              </span>
            </div>
            {rx.diagnosis && (
              <p className="text-sm font-medium mt-1.5">{rx.diagnosis}</p>
            )}
            {rx.icd10_codes.length > 0 && (
              <p className="text-[11px] text-muted-foreground font-mono mt-0.5">
                {rx.icd10_codes.join(", ")}
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            {isSigned && <PrescriptionPDFButton prescriptionId={rx.id} />}
          </div>
        </div>

        <ul className="space-y-1.5">
          {rx.drugs.map((d, i) => (
            <li
              key={i}
              className="flex items-start gap-2 rounded-md border bg-muted/40 px-2.5 py-2 text-xs"
            >
              <Pill className="h-3.5 w-3.5 mt-0.5 text-emerald-700 shrink-0" aria-hidden />
              <div className="flex-1 min-w-0">
                <p className="font-medium">{d.name}</p>
                <p className="text-muted-foreground">
                  {d.dose} · {d.frequency} · {t.doctor.prescription.routes[d.route]} · {d.duration}
                </p>
                {d.instructions && (
                  <p className="text-[11px] text-muted-foreground italic mt-0.5">
                    {d.instructions}
                  </p>
                )}
              </div>
            </li>
          ))}
        </ul>

        {rx.interaction_result &&
          (rx.interaction_result.interactions.length > 0 ||
           rx.interaction_result.allergy_conflicts.length > 0) && (
          <p className="text-[11px] text-amber-700 inline-flex items-center gap-1.5">
            <FileSignature className="h-3 w-3" aria-hidden />
            Interaction notes recorded — open the print view for full detail.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
