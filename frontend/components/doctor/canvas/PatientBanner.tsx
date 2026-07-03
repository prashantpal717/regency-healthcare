"use client";

import Link from "next/link";
import { ArrowLeft, AlertTriangle, BedDouble, Phone, Hash, Droplet, User } from "lucide-react";
import { useMutation } from "@tanstack/react-query";

import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { ipdApi, type ApiError, type PatientCanvas } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";

const GENDER_LABEL: Record<PatientCanvas["gender"], string> = {
  M: "Male",
  F: "Female",
  O: "Other",
};

interface PatientBannerProps {
  patient: PatientCanvas;
}

export function PatientBanner({ patient }: PatientBannerProps) {
  const { t } = useI18n();
  const hasAllergies = patient.allergies.length > 0;

  const adviseAdmission = useMutation({
    mutationFn: () => ipdApi.adviseAdmission({ patient_id: patient.id }),
    onSuccess: () => toast({ title: t.doctor.canvas.admissionAdvised }),
    onError: (e: unknown) => {
      const err = e as ApiError;
      const description =
        err?.status === 400
          ? t.doctor.canvas.admissionAdviseNeedsRegisteredPatient
          : t.doctor.canvas.admissionAdviseFailed;
      toast({ title: t.doctor.canvas.admissionAdviseFailed, description, variant: "destructive" });
    },
  });

  return (
    // NOTE: This wrapper used to be `sticky top-16` so the patient identity
    // (name/MRN/allergies) stayed visible while scrolling. It was removed
    // because the banner is full-width and ~200 px tall — sticking it at
    // `top-16` caused the right-column AI Co-Pilot sidebar (also pinned at
    // `top-16`) to scroll BEHIND the banner, hiding the AI summary content.
    // The doctor-header breadcrumb keeps "Patients" context visible.
    <div className="space-y-3">
      <Link
        href="/doctor/queue"
        className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-emerald-700 transition-colors"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
        {t.doctor.canvas.backToQueue}
      </Link>

      <Card className="overflow-hidden">
        <CardContent className="p-4 sm:p-5">
          <div className="flex flex-wrap gap-4 items-start">
            {/* Avatar */}
            <div className="h-14 w-14 rounded-2xl bg-emerald-500/10 ring-1 ring-emerald-500/20 flex items-center justify-center shrink-0">
              <User className="h-6 w-6 text-emerald-700" aria-hidden />
            </div>

            <div className="flex-1 min-w-0">
              {/* Name + meta line */}
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <h2 className="text-lg sm:text-xl font-bold tracking-tight">
                  {patient.name}
                </h2>
                <span className="text-xs text-muted-foreground tabular-nums">
                  {patient.age}y · {GENDER_LABEL[patient.gender]} · DOB {formatDate(patient.dob)}
                </span>
              </div>

              {/* Inline info chips */}
              <div className="flex flex-wrap gap-x-4 gap-y-1.5 mt-2 text-xs text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <Hash className="h-3.5 w-3.5" aria-hidden />
                  <span className="font-mono">{patient.mrn}</span>
                </span>
                <span className="inline-flex items-center gap-1">
                  <Droplet className="h-3.5 w-3.5" aria-hidden />
                  {patient.blood_group}
                </span>
                <span className="inline-flex items-center gap-1">
                  <Phone className="h-3.5 w-3.5" aria-hidden />
                  {patient.phone}
                </span>
              </div>
            </div>

            <Button
              variant="outline"
              size="sm"
              className="shrink-0"
              disabled={adviseAdmission.isPending}
              onClick={() => adviseAdmission.mutate()}
            >
              <BedDouble className="mr-1.5 h-3.5 w-3.5" aria-hidden />
              {adviseAdmission.isPending ? t.doctor.canvas.advisingAdmission : t.doctor.canvas.adviseAdmission}
            </Button>
          </div>

          {/* Allergy banner */}
          <div
            className={cn(
              "mt-4 flex items-start gap-2 rounded-md px-3 py-2 text-xs",
              hasAllergies
                ? "bg-rose-50 border border-rose-200 text-rose-800"
                : "bg-emerald-50 border border-emerald-200 text-emerald-800"
            )}
          >
            <AlertTriangle
              className={cn(
                "h-3.5 w-3.5 mt-0.5 shrink-0",
                hasAllergies ? "text-rose-600" : "text-emerald-600"
              )}
              aria-hidden
            />
            <div>
              <p className="font-semibold mb-0.5">
                {t.doctor.canvas.allergiesLabel}
              </p>
              {hasAllergies ? (
                <div className="flex flex-wrap gap-1.5">
                  {patient.allergies.map((a) => (
                    <span
                      key={a}
                      className="inline-block bg-rose-100 text-rose-800 rounded-full px-2 py-0.5 text-[11px] font-medium"
                    >
                      {a}
                    </span>
                  ))}
                </div>
              ) : (
                <span className="text-[11px]">{t.doctor.canvas.noAllergies}</span>
              )}
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
