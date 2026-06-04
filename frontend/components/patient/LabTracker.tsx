"use client";

/**
 * Patient lab live tracker (L1-E).
 *
 * Shows in-flight lab orders as a 5-step progress strip (Ordered →
 * Collected → Received → Processing → Ready), polled every 8 s. Released
 * orders drop off here and appear in the lab-reports list below. Renders
 * nothing when there is no active order, so it is safe to always mount.
 *
 * Caregiver-aware: resolves the effective patient (`acting ?? self`) and
 * keys the query on it, per the patient-portal cache invariant.
 */

import { useQuery } from "@tanstack/react-query";
import { FlaskConical, CheckCircle2 } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { labReportsApi } from "@/lib/api";
import { cn } from "@/lib/utils";

const STEP_KEYS = ["ordered", "collected", "received", "processing", "ready"] as const;

export function LabTracker() {
  const { t } = useI18n();
  const tr = t.lab.tracker;

  const acting = useAppStore((s) => s.activeDependentId);
  const selfPatientId = useAppStore((s) => s.patientId);
  const patientId = acting ?? selfPatientId;

  const orders = useQuery({
    queryKey: ["lab-tracker", acting ?? "self"],
    queryFn: () => labReportsApi.patientOrders(patientId!),
    enabled: !!patientId,
    refetchInterval: 8000,
  });

  if (!orders.data || orders.data.length === 0) return null;

  return (
    <Card className="border-teal-500/30">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <FlaskConical className="h-4 w-4 text-teal-600" aria-hidden />
          {tr.title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        {orders.data.map((o) => (
          <div key={o.id} className="space-y-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {o.tests.map((test, i) => (
                <Badge key={i} variant="secondary" className="font-normal">
                  {test.test_name_en}
                </Badge>
              ))}
              {o.hospital_name && (
                <span className="text-xs text-muted-foreground ml-1">{o.hospital_name}</span>
              )}
            </div>

            {/* 5-step strip */}
            <ol className="flex items-center" aria-label={tr.title}>
              {STEP_KEYS.map((key, i) => {
                const done = i < o.step;
                const current = i === o.step;
                const reached = i <= o.step;
                return (
                  <li key={key} className="flex items-center flex-1 last:flex-none">
                    <div className="flex flex-col items-center gap-1">
                      <span
                        className={cn(
                          "flex h-7 w-7 items-center justify-center rounded-full border text-xs font-semibold transition-colors",
                          reached
                            ? "bg-teal-600 border-teal-600 text-white"
                            : "bg-background border-input text-muted-foreground",
                          current && "ring-2 ring-teal-500/30",
                        )}
                      >
                        {done ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : i + 1}
                      </span>
                      <span
                        className={cn(
                          "text-[10px] whitespace-nowrap",
                          reached ? "text-teal-700 font-medium" : "text-muted-foreground",
                        )}
                      >
                        {(tr.steps as Record<string, string>)[key]}
                      </span>
                    </div>
                    {i < STEP_KEYS.length - 1 && (
                      <span
                        className={cn(
                          "h-0.5 flex-1 mx-1 mt-[-14px]",
                          i < o.step ? "bg-teal-600" : "bg-input",
                        )}
                        aria-hidden
                      />
                    )}
                  </li>
                );
              })}
            </ol>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
