"use client";

import Link from "next/link";
import { Activity, Star, Percent } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import type { DoctorCard } from "@/lib/api";

export interface TriageData {
  severity: "emergency" | "urgent" | "routine";
  specialty: string;
  confidence: number;
  suggested_doctors: DoctorCard[];
}

const SEVERITY_VARIANT: Record<
  TriageData["severity"],
  "destructive" | "warning" | "success"
> = {
  emergency: "destructive",
  urgent: "warning",
  routine: "success",
};

interface Props {
  triage: TriageData;
}

export function TriageCard({ triage }: Props) {
  const { t } = useI18n();

  const severityLabel = t.aria.triage[triage.severity];

  return (
    <div className="rounded-lg border bg-card p-4 space-y-3 text-sm">
      <p className="font-semibold text-xs uppercase tracking-wide text-muted-foreground flex items-center gap-1.5">
        <Activity className="h-3.5 w-3.5" aria-hidden />
        {t.aria.triage.title}
      </p>

      <div className="grid grid-cols-3 gap-2">
        <div className="rounded-md bg-muted p-2 text-center">
          <p className="text-xs text-muted-foreground">{t.aria.triage.severity}</p>
          <Badge variant={SEVERITY_VARIANT[triage.severity]} className="mt-1 text-xs">
            {severityLabel}
          </Badge>
        </div>
        <div className="rounded-md bg-muted p-2 text-center col-span-2">
          <p className="text-xs text-muted-foreground">{t.aria.triage.specialty}</p>
          <p className="font-semibold mt-0.5 truncate">{triage.specialty}</p>
        </div>
      </div>

      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Percent className="h-3 w-3" aria-hidden />
        {t.aria.triage.confidence}:
        <span className="font-semibold text-foreground">
          {Math.round(triage.confidence * 100)}%
        </span>
      </div>

      {triage.suggested_doctors.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground">
            {t.aria.triage.suggestedDoctors}
          </p>
          {triage.suggested_doctors.slice(0, 2).map((doc) => (
            <div
              key={doc.id}
              className="flex items-center justify-between gap-2 rounded-md border p-2"
            >
              <div className="min-w-0">
                <p className="font-medium truncate text-xs">{doc.name}</p>
                <p className="text-muted-foreground truncate text-xs">{doc.specialty}</p>
              </div>
              <div className="flex items-center gap-0.5 text-amber-500 text-xs shrink-0">
                <Star className="h-3 w-3 fill-amber-500" aria-hidden />
                {doc.rating}
              </div>
            </div>
          ))}
          <Button size="sm" className="w-full text-xs h-8" asChild>
            <Link href={`/doctors?specialty=${encodeURIComponent(triage.specialty)}`}>
              {t.aria.triage.bookAppointment}
            </Link>
          </Button>
        </div>
      )}
    </div>
  );
}
