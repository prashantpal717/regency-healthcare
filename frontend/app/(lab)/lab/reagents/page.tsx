"use client";

/**
 * Reagent lots (L3-B) — consumable traceability with expiry/stock alerts.
 *
 * Lists lots (soonest expiry first) with a derived status badge and an
 * inline "add lot" form. Status colours surface near-expiry / low / expired
 * lots so a tech swaps them before a run is affected.
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Plus } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";
import type { LabBadgeVariant } from "@/lib/lab/labStatus";

function reagentVariant(status: string): LabBadgeVariant {
  switch (status) {
    case "expired": return "destructive";
    case "near_expiry": return "warning";
    case "low": return "warning";
    default: return "success";
  }
}

export default function LabReagentsPage() {
  const { t } = useI18n();
  const r = t.lab.reagents;
  const qc = useQueryClient();

  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: "", lot_number: "", vendor: "", qty: "", expiry: "" });

  const lots = useQuery({
    queryKey: ["lab", "reagents"],
    queryFn: () => labApi.reagents(),
    refetchInterval: 30000,
  });

  const create = useMutation({
    mutationFn: () =>
      labApi.reagentCreate({
        name: form.name.trim(),
        lot_number: form.lot_number.trim(),
        vendor: form.vendor || null,
        quantity_on_hand: form.qty ? Number(form.qty) : 0,
        expiry_date: form.expiry || null,
      }),
    onSuccess: () => {
      toast({ title: r.saved });
      setForm({ name: "", lot_number: "", vendor: "", qty: "", expiry: "" });
      setAdding(false);
      qc.invalidateQueries({ queryKey: ["lab", "reagents"] });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const statusLabel = (s: string) =>
    s === "ok" ? r.statusOk
    : s === "low" ? r.statusLow
    : s === "near_expiry" ? r.statusNearExpiry
    : s === "expired" ? r.statusExpired
    : s;

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-foreground">{r.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{r.subtitle}</p>
        </div>
        <Button variant="outline" size="sm" onClick={() => setAdding((a) => !a)}>
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />
          {r.add}
        </Button>
      </div>

      {adding && (
        <Card>
          <CardContent className="py-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Input placeholder={r.name} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <Input placeholder={r.lot} value={form.lot_number} onChange={(e) => setForm({ ...form, lot_number: e.target.value })} />
            <Input placeholder={r.vendor} value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} />
            <Input type="number" placeholder={r.qty} value={form.qty} onChange={(e) => setForm({ ...form, qty: e.target.value })} />
            <Input type="date" aria-label={r.expiry} value={form.expiry} onChange={(e) => setForm({ ...form, expiry: e.target.value })} />
            <Button
              onClick={() => create.mutate()}
              disabled={!form.name.trim() || !form.lot_number.trim() || create.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white"
            >
              {r.save}
            </Button>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FlaskConical className="h-4 w-4 text-teal-600" aria-hidden />
            {r.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {lots.isLoading ? (
            <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !lots.data || lots.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{r.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{r.name}</th>
                    <th className="py-2 pr-3 font-medium">{r.lot}</th>
                    <th className="py-2 pr-3 font-medium">{r.analyte}</th>
                    <th className="py-2 pr-3 font-medium">{r.qty}</th>
                    <th className="py-2 pr-3 font-medium">{r.expiry}</th>
                    <th className="py-2 font-medium" aria-label="status" />
                  </tr>
                </thead>
                <tbody>
                  {lots.data.map((lot) => (
                    <tr key={lot.id} className="border-b last:border-0">
                      <td className="py-2 pr-3 font-medium text-foreground">{lot.name}</td>
                      <td className="py-2 pr-3 font-mono text-xs">{lot.lot_number}</td>
                      <td className="py-2 pr-3 text-xs text-muted-foreground">{lot.test_name ?? "—"}</td>
                      <td className="py-2 pr-3 tabular-nums">{lot.quantity_on_hand} {lot.unit ?? ""}</td>
                      <td className="py-2 pr-3 text-xs text-muted-foreground">
                        {lot.expiry_date ? formatDate(lot.expiry_date) : "—"}
                      </td>
                      <td className="py-2">
                        <Badge variant={reagentVariant(lot.status)}>{statusLabel(lot.status)}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
