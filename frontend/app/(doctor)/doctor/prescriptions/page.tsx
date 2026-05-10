"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight, CalendarClock, FileSignature, FileText, Pill,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { prescriptionsApi, type Prescription } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime } from "@/lib/utils/format";
import { PrescriptionPDFButton } from "@/components/doctor/prescription/PrescriptionPDFButton";
import { cn } from "@/lib/utils";

/**
 * Cross-patient prescription history. Issuing a new Rx happens inside the
 * patient canvas (Notes/Prescriptions tab); this page is the read-only
 * audit trail across every patient the doctor has prescribed for.
 */
export default function PrescriptionsIndexPage() {
  const { t, isHindi } = useI18n();

  const { data, isLoading } = useQuery({
    queryKey: ["doctor", "prescriptions"],
    queryFn: prescriptionsApi.listForDoctor,
    refetchInterval: 60_000,
  });

  return (
    <div className="space-y-6 sm:space-y-8 max-w-6xl">
      <header>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-emerald-600 mb-3">
          {t.doctor.eyebrow}
        </p>
        <h1
          className={cn(
            "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
            isHindi && "font-hindi"
          )}
        >
          {t.doctor.prescription.title}
        </h1>
        <p
          className={cn(
            "text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl",
            isHindi && "font-hindi"
          )}
        >
          Recent prescriptions you have issued. Open a patient from the queue to
          create a new one.
        </p>
      </header>

      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-32 rounded-xl" />
          ))}
        </div>
      ) : !data || data.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-muted-foreground">
          <FileText className="h-10 w-10 opacity-30" aria-hidden />
          <p className="text-sm">{t.doctor.prescription.empty}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {data.map((rx) => (
            <PrescriptionRow key={rx.id} rx={rx} />
          ))}
        </div>
      )}
    </div>
  );
}

function PrescriptionRow({ rx }: { rx: Prescription }) {
  const { t } = useI18n();
  const isSigned = rx.status === "SIGNED";

  return (
    <Card className="hover:shadow-md transition-shadow">
      <CardContent className="p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <Badge variant={isSigned ? "success" : "warning"} className="text-[10px]">
                {isSigned ? t.doctor.prescription.signed : t.doctor.notes.draftBadge}
              </Badge>
              <Link
                href={`/doctor/patients/${rx.patient_id}`}
                className="text-base font-semibold hover:text-primary inline-flex items-center gap-1"
              >
                {rx.patient_name}
                <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
              <span className="text-[11px] text-muted-foreground inline-flex items-center gap-1">
                <CalendarClock className="h-3 w-3" aria-hidden />
                {formatDateTime(rx.signed_at ?? rx.created_at)}
              </span>
            </div>
            {rx.diagnosis && (
              <p className="text-xs text-muted-foreground mt-1.5">
                <FileSignature className="inline h-3 w-3 mr-1" aria-hidden />
                {rx.diagnosis}
              </p>
            )}
            <ul className="flex flex-wrap gap-1.5 mt-2">
              {rx.drugs.map((d, i) => (
                <li
                  key={i}
                  className="text-[11px] inline-flex items-center gap-1 rounded-full border bg-muted/40 px-2 py-0.5"
                >
                  <Pill className="h-3 w-3 text-emerald-700" aria-hidden />
                  {d.name} <span className="text-muted-foreground">· {d.frequency}</span>
                </li>
              ))}
            </ul>
          </div>

          {isSigned && (
            <div className="shrink-0">
              <PrescriptionPDFButton prescriptionId={rx.id} />
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
