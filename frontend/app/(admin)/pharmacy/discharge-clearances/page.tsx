"use client";

/**
 * Pharmacy — Pending Discharge Clearances (IPD portal Phase 3 hook, G6).
 *
 * Admissions whose milestone discharge workflow is waiting on the
 * pharmacy gate (returns/credits should clear before the final bill).
 * Read-only worklist filter + a one-tap "Clear" action that calls the
 * same generic discharge-clearance endpoint the IPD portal itself uses —
 * no new clearance mechanism, just a pharmacy-scoped view over it.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ClipboardList } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/lib/hooks/useToast";
import { useI18n } from "@/lib/hooks/useI18n";
import { pharmacyPortalApi, ipdPortalApi, type ApiError } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";

const POLL_MS = 30_000;

function DischargeClearancesBody() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const c = t.ipd.dischargeClearances;

  const { data: rows = [], isLoading } = useQuery({
    queryKey: ["pharmacy", "discharge-clearances"],
    queryFn: pharmacyPortalApi.dischargeClearances,
    refetchInterval: POLL_MS,
  });

  async function clear(admissionId: string) {
    try {
      await ipdPortalApi.clearDischargeGate(admissionId, "pharmacy");
      toast({ title: c.cleared });
      qc.invalidateQueries({ queryKey: ["pharmacy", "discharge-clearances"] });
    } catch (e: unknown) {
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" });
    }
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-primary" aria-hidden />
          {c.title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {isLoading ? (
          Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14 rounded-xl" />)
        ) : rows.length === 0 ? (
          <p className="text-sm text-muted-foreground py-4">{c.empty}</p>
        ) : (
          rows.map((r) => (
            <div
              key={r.admission_id}
              className="flex items-center justify-between rounded-md border p-3"
            >
              <div>
                <p className="text-sm font-medium">
                  {r.patient_name} <Badge variant="secondary" className="ml-1 text-[10px]">{r.admission_no ?? "—"}</Badge>
                </p>
                <p className="text-xs text-muted-foreground">
                  {r.ward_name ?? "—"} · {r.bed_number ?? "—"} · {formatDate(r.initiated_at)}
                </p>
              </div>
              <Button size="sm" onClick={() => clear(r.admission_id)}>
                <CheckCircle2 className="h-3.5 w-3.5 mr-1" aria-hidden />
                {c.clear}
              </Button>
            </div>
          ))
        )}
      </CardContent>
    </Card>
  );
}

export default function PharmacyDischargeClearancesPage() {
  return (
    <AdminGuard allow={["admin", "pharmacist"]} portal="pharmacy">
      <DischargeClearancesBody />
    </AdminGuard>
  );
}
