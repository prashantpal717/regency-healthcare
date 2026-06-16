"use client";

/**
 * Unit inventory — FEFO-ordered stock with filters + discard (Phase 1).
 *
 * Lists every blood unit ordered by nearest expiry. Expiring-soon units are
 * flagged. Officers can discard a unit (wastage) with a reason. Filters by
 * component, blood group, and status.
 */

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Boxes, AlertTriangle, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi, type ApiError, type BloodGroup, type ComponentTypeValue } from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { unitStatusVariant } from "@/lib/blood-bank/bloodBankStatus";
import { formatDate } from "@/lib/utils/format";

const COMPONENTS: ComponentTypeValue[] = ["prbc", "ffp", "platelet", "cryoprecipitate", "whole_blood", "prp"];
const GROUPS: BloodGroup[] = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];
const STATUSES = ["available", "quarantine", "reserved", "discarded", "expired"];

export default function InventoryPage() {
  const { t } = useI18n();
  const m = t.bloodBank.inventory;
  const qc = useQueryClient();

  const [component, setComponent] = useState("");
  const [group, setGroup] = useState("");
  const [status, setStatus] = useState("available");
  const [discardId, setDiscardId] = useState<string | null>(null);
  const [reason, setReason] = useState("");

  const units = useQuery({
    queryKey: ["blood-bank", "units", component, group, status],
    queryFn: () =>
      bloodBankApi.listUnits({
        component_type: component || undefined,
        blood_group: group || undefined,
        status: status || undefined,
        size: 200,
      }),
    refetchInterval: 15000,
  });

  const discard = useMutation({
    mutationFn: (unitId: string) => bloodBankApi.discardUnit(unitId, reason.trim()),
    onSuccess: () => {
      toast({ title: m.discarded });
      setDiscardId(null);
      setReason("");
      qc.invalidateQueries({ queryKey: ["blood-bank", "units"] });
      qc.invalidateQueries({ queryKey: ["blood-bank", "metrics"] });
    },
    onError: (e: unknown) =>
      toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const componentLabel = (c: string) => (t.bloodBank.components as Record<string, string>)[c] ?? c;
  const statusLabel = (s: string) => (t.bloodBank.unitStatus as Record<string, string>)[s] ?? s;

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-2">
        <select value={component} onChange={(e) => setComponent(e.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm" aria-label={m.component}>
          <option value="">{m.filterComponent}</option>
          {COMPONENTS.map((c) => <option key={c} value={c}>{componentLabel(c)}</option>)}
        </select>
        <select value={group} onChange={(e) => setGroup(e.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm" aria-label={m.group}>
          <option value="">{m.filterGroup}</option>
          {GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm" aria-label={m.status}>
          <option value="">{m.filterStatus}</option>
          {STATUSES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
        </select>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Boxes className="h-4 w-4 text-red-600" aria-hidden />
            {m.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {units.isLoading ? (
            <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
          ) : units.isError ? (
            <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
          ) : !units.data || units.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{m.empty}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.unit}</th>
                    <th className="py-2 pr-3 font-medium">{m.component}</th>
                    <th className="py-2 pr-3 font-medium">{m.group}</th>
                    <th className="py-2 pr-3 font-medium">{m.expiry}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="status" />
                    <th className="py-2 font-medium text-right" aria-label="actions" />
                  </tr>
                </thead>
                <tbody>
                  {units.data.map((u) => (
                    <tr key={u.id} className="border-b last:border-0 hover:bg-accent/40 align-top">
                      <td className="py-2.5 pr-3 font-mono text-xs text-muted-foreground">{u.unit_number}</td>
                      <td className="py-2.5 pr-3 text-foreground">{componentLabel(u.component_type)}</td>
                      <td className="py-2.5 pr-3"><Badge variant="destructive">{u.blood_group}</Badge></td>
                      <td className="py-2.5 pr-3 text-xs">
                        <span className={u.is_expiring_soon ? "text-amber-600 font-medium" : "text-muted-foreground"}>
                          {formatDate(u.expiry_date)}
                        </span>
                        {u.is_expiring_soon && (
                          <span className="ml-1 inline-flex items-center gap-0.5 text-[10px] text-amber-600">
                            <AlertTriangle className="h-3 w-3" aria-hidden />
                            {typeof u.days_to_expiry === "number" ? `${u.days_to_expiry}d` : m.expiringSoon}
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 pr-3"><Badge variant={unitStatusVariant(u.status)}>{statusLabel(u.status)}</Badge></td>
                      <td className="py-2.5 text-right">
                        {(u.status === "available" || u.status === "quarantine") && (
                          discardId === u.id ? (
                            <div className="flex items-center justify-end gap-1.5">
                              <Input
                                value={reason}
                                onChange={(e) => setReason(e.target.value)}
                                placeholder={m.discardReason}
                                className="h-8 w-40"
                              />
                              <Button
                                variant="destructive"
                                size="sm"
                                disabled={reason.trim().length < 2 || discard.isPending}
                                onClick={() => discard.mutate(u.id)}
                              >
                                {m.discard}
                              </Button>
                              <Button variant="ghost" size="sm" onClick={() => { setDiscardId(null); setReason(""); }}>
                                {t.bloodBank.common.cancel}
                              </Button>
                            </div>
                          ) : (
                            <Button variant="ghost" size="sm" onClick={() => { setDiscardId(u.id); setReason(""); }}>
                              <Trash2 className="h-3.5 w-3.5 mr-1" aria-hidden />
                              {m.discard}
                            </Button>
                          )
                        )}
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
