"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Pill, AlertTriangle, CheckCircle, RefreshCw } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { portalApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PortalEmptyState } from "@/components/patient/PortalEmptyState";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { formatDate, daysUntil } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

export default function MedicationsPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  // Cache slot per caregiver context — see vitals page for the rationale.
  const acting = useAppStore((s) => s.activeDependentId);

  const { data = [], isLoading } = useQuery({
    queryKey: ["portal", "medications", acting ?? "self"],
    queryFn: portalApi.medications,
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  const refillCount = data.filter((m) => {
    const days = m.refill_due ? daysUntil(m.refill_due) : null;
    return days !== null && days <= 7;
  }).length;

  return (
    <div className="space-y-6">
      <PortalPageHero
        title={t.portal.medications}
        subtitle={t.portal.medicationsSubtitle}
        actions={!isLoading && refillCount > 0 ? (
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-amber-50 border border-amber-200 text-sm text-amber-700 motion-safe:animate-pulse">
            <AlertTriangle className="h-4 w-4" aria-hidden />
            <span className="font-medium">{refillCount} refill{refillCount > 1 ? "s" : ""} due soon</span>
          </div>
        ) : undefined}
      />

      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
        </div>
      ) : data.length === 0 ? (
        <PortalEmptyState
          icon={Pill}
          title={t.portal.noMedications}
          description={t.portal.empty.medsDesc}
        />
      ) : (
        <div className="space-y-3">
          {data.map((med, idx) => {
            const refillDays = med.refill_due ? daysUntil(med.refill_due) : null;
            const isRefillSoon = refillDays !== null && refillDays <= 7;

            return (
              <Card
                key={med.id}
                className={cn(
                  "transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-blue-500/5",
                  isRefillSoon && "border-amber-300 hover:shadow-amber-500/10",
                  "animate-in fade-in slide-in-from-bottom-3 duration-500",
                )}
                style={{ animationDelay: `${50 * idx}ms` }}
              >
                <CardContent className="p-4">
                  <div className="flex items-start gap-4">
                    <div className="h-10 w-10 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
                      <Pill className="h-5 w-5 text-primary" aria-hidden />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2 flex-wrap">
                        <div>
                          <h3 className="font-semibold">{med.name}</h3>
                          <p className="text-sm text-muted-foreground">
                            {med.dosage} · {med.frequency}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {med.with_food && (
                            <Badge variant="outline" className="text-xs">
                              {t.portal.withFood}
                            </Badge>
                          )}
                          {isRefillSoon ? (
                            <Badge variant="warning" className="text-xs gap-1">
                              <AlertTriangle className="h-3 w-3" aria-hidden />
                              {t.portal.refillDue}
                              {refillDays !== null && refillDays >= 0
                                ? ` in ${refillDays}d`
                                : " (overdue)"}
                            </Badge>
                          ) : (
                            <Badge variant="success" className="text-xs gap-1">
                              <CheckCircle className="h-3 w-3" aria-hidden />
                              Active
                            </Badge>
                          )}
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-3 mt-3 pt-3 border-t">
                        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                          <span>Started: {formatDate(med.start_date)}</span>
                          {med.end_date && <span>Until: {formatDate(med.end_date)}</span>}
                          {med.refill_due && (
                            <span className={isRefillSoon ? "text-amber-700 font-semibold" : ""}>
                              Refill by: {formatDate(med.refill_due)}
                            </span>
                          )}
                        </div>

                        {/* Inline refill shortcut. Medication has no FK to a
                            Prescription on the model side, so the button
                            deep-links the patient into /portal/prescriptions
                            where they pick the matching rx and tap "Request
                            refill" there. Saves one click over plain nav. */}
                        <Button
                          asChild
                          size="sm"
                          variant={isRefillSoon ? "default" : "outline"}
                          className={cn(
                            "h-8 text-xs gap-1.5",
                            isRefillSoon && "shadow-md shadow-amber-500/30",
                          )}
                        >
                          <Link href="/portal/prescriptions">
                            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
                            {isRefillSoon ? "Request refill" : "Refill"}
                          </Link>
                        </Button>
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
