"use client";

import { useQuery } from "@tanstack/react-query";
import { Pill, AlertTriangle, CheckCircle } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { portalApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, daysUntil } from "@/lib/utils/format";

export default function MedicationsPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();

  const { data = [], isLoading } = useQuery({
    queryKey: ["portal", "medications"],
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
      {/* Page header */}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.15em] uppercase text-blue-600/80 mb-1">
            PATIENT PORTAL
          </p>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">{t.portal.medications}</h1>
          <p className="text-sm text-muted-foreground mt-1">{t.portal.medicationsSubtitle}</p>
        </div>
        {!isLoading && refillCount > 0 && (
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-amber-50 border border-amber-200 text-sm text-amber-700 shrink-0">
            <AlertTriangle className="h-4 w-4" aria-hidden />
            <span className="font-medium">{refillCount} refill{refillCount > 1 ? "s" : ""} due soon</span>
          </div>
        )}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
        </div>
      ) : data.length === 0 ? (
        <p className="text-muted-foreground">{t.portal.noMedications}</p>
      ) : (
        <div className="space-y-3">
          {data.map((med) => {
            const refillDays = med.refill_due ? daysUntil(med.refill_due) : null;
            const isRefillSoon = refillDays !== null && refillDays <= 7;

            return (
              <Card key={med.id} className={isRefillSoon ? "border-amber-300" : ""}>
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
                      <div className="flex gap-4 mt-2 text-xs text-muted-foreground">
                        <span>Started: {formatDate(med.start_date)}</span>
                        {med.end_date && <span>Until: {formatDate(med.end_date)}</span>}
                        {med.refill_due && (
                          <span>Refill by: {formatDate(med.refill_due)}</span>
                        )}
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
