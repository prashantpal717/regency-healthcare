"use client";

import Link from "next/link";
import { ArrowRight, BedDouble, CalendarClock, FileText, Stethoscope } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import type { IPDAdmission } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

interface IPDPatientCardProps {
  admission: IPDAdmission;
}

const WARD_TONE: Record<string, string> = {
  ICU:        "bg-rose-100 text-rose-700 border-rose-200",
  Cardiology: "bg-blue-100 text-blue-700 border-blue-200",
  General:    "bg-emerald-100 text-emerald-700 border-emerald-200",
};

export function IPDPatientCard({ admission }: IPDPatientCardProps) {
  const { t } = useI18n();
  const a = admission;
  const isDischarged = a.status === "DISCHARGED";
  const wardTone = WARD_TONE[a.ward] ?? "bg-muted text-muted-foreground border-border";

  return (
    <Link
      href={`/doctor/ipd/${a.id}`}
      className={cn("block group", isDischarged && "opacity-60")}
    >
      <Card className="transition-all group-hover:shadow-md group-hover:-translate-y-0.5">
        <CardContent className="p-4 sm:p-5 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="font-semibold text-base">{a.patient_name}</p>
              <p className="text-[11px] text-muted-foreground">
                {a.patient_age}y · {a.patient_gender}
              </p>
            </div>
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                wardTone
              )}
            >
              <BedDouble className="h-3 w-3" aria-hidden />
              {a.ward} · {a.bed_number}
            </span>
          </div>

          <p className="text-sm leading-snug">
            <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
              {t.doctor.ipd.diagnosis}{" "}
            </span>
            {a.admission_diagnosis}
          </p>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t text-[11px] text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <CalendarClock className="h-3 w-3" aria-hidden />
              {t.doctor.ipd.admittedOn} {formatDate(a.admitted_at)}
            </span>
            <span className="inline-flex items-center gap-1">
              <FileText className="h-3 w-3" aria-hidden />
              {a.notes_count} {a.notes_count === 1 ? "note" : "notes"}
            </span>
            {isDischarged ? (
              <Badge variant="secondary" className="text-[10px]">
                <Stethoscope className="h-3 w-3 mr-1" aria-hidden />
                Discharged
              </Badge>
            ) : (
              <span className="inline-flex items-center gap-0.5 text-emerald-700 font-medium">
                Open
                <ArrowRight className="h-3 w-3" aria-hidden />
              </span>
            )}
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}
