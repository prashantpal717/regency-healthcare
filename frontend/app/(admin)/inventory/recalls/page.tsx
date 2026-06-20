"use client";

/**
 * Inventory portal — Recalls (Phase 5).
 *
 * Raise a recall (quarantines every matching batch across stores), trace a
 * batch (current locations + GRN inbound provenance), and close recalls.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Loader2, Search, ShieldAlert, X } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, inventoryPortalApi, ApiError,
  type InventoryRecallRow, type InventoryRecallTrace,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const CLASS_VARIANT: Record<string, "destructive" | "warning" | "secondary"> = {
  class_i: "destructive", class_ii: "warning", class_iii: "secondary",
};

function CreateRecallForm({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [batchNumber, setBatchNumber] = useState("");
  const [recallClass, setRecallClass] = useState("class_ii");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => inventoryPortalApi.createRecall({ batch_number: batchNumber, hospital_id: hospitalId, recall_class: recallClass, reason: reason || undefined }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["inventory"] }); onDone(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-md">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.recalls.add}</h2>
          <label className="text-sm">{t.inventory.recalls.batchNumber}
            <Input value={batchNumber} onChange={(e) => setBatchNumber(e.target.value)} />
          </label>
          <label className="text-sm">{t.inventory.recalls.recallClass}
            <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={recallClass} onChange={(e) => setRecallClass(e.target.value)}>
              <option value="class_i">{t.inventory.recalls.classI}</option>
              <option value="class_ii">{t.inventory.recalls.classII}</option>
              <option value="class_iii">{t.inventory.recalls.classIII}</option>
            </select>
          </label>
          <label className="text-sm">{t.inventory.recalls.reason}
            <Input value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={onDone} disabled={create.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); create.mutate(); }} disabled={batchNumber.trim().length < 1 || create.isPending}>
              {create.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.recalls.creating}</> : t.inventory.recalls.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function TraceModal({ trace, onClose }: { trace: InventoryRecallTrace; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-2xl">
        <CardContent className="max-h-[85vh] space-y-4 overflow-auto p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">{t.inventory.recalls.traceTitle} · <span className="font-mono">{trace.batch_number}</span></h2>
            <button onClick={onClose} className="text-gray-400 hover:text-gray-700"><X className="h-5 w-5" /></button>
          </div>
          <div>
            <h3 className="mb-1 text-sm font-semibold text-gray-700">{t.inventory.recalls.locations} · {t.inventory.recalls.onHand} {trace.total_on_hand}</h3>
            {trace.locations.length === 0 ? <p className="text-xs text-gray-400">{t.inventory.recalls.noLocations}</p> : (
              <table className="w-full text-sm">
                <tbody className="divide-y divide-gray-50">
                  {trace.locations.map((l) => (
                    <tr key={l.batch_id}>
                      <td className="py-1.5">{l.item_name_en}</td>
                      <td className="py-1.5 text-gray-600">{l.store_name_en}</td>
                      <td className="py-1.5 text-right tabular-nums">{l.quantity_available}</td>
                      <td className="py-1.5 text-right"><Badge variant={l.status === "recalled" ? "destructive" : "secondary"} className="text-[10px]">{l.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div>
            <h3 className="mb-1 text-sm font-semibold text-gray-700">{t.inventory.recalls.receipts}</h3>
            {trace.receipts.length === 0 ? <p className="text-xs text-gray-400">—</p> : (
              <table className="w-full text-sm">
                <tbody className="divide-y divide-gray-50">
                  {trace.receipts.map((r, i) => (
                    <tr key={i}>
                      <td className="py-1.5 font-mono text-xs text-gray-700">{r.grn_number}</td>
                      <td className="py-1.5 text-gray-600">{r.store_name_en}</td>
                      <td className="py-1.5 text-gray-500">{r.vendor_name ?? "—"}</td>
                      <td className="py-1.5 text-right tabular-nums">{r.quantity}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function RecallsInner() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [showCreate, setShowCreate] = useState(false);
  const [trace, setTrace] = useState<InventoryRecallTrace | null>(null);

  const { data: recalls, isLoading } = useQuery({
    queryKey: ["inventory", "recalls", effective],
    queryFn: () => inventoryPortalApi.listRecalls(effective),
    enabled: !!effective,
  });

  const close = useMutation({ mutationFn: (id: string) => inventoryPortalApi.closeRecall(id), onSuccess: () => queryClient.invalidateQueries({ queryKey: ["inventory", "recalls"] }) });
  const doTrace = useMutation({
    mutationFn: (r: InventoryRecallRow) => inventoryPortalApi.recallTrace({ batch_number: r.batch_number, item_id: r.item_id ?? undefined }),
    onSuccess: (data) => setTrace(data),
  });
  const statusLabel = (s: string) => s === "open" ? t.inventory.recalls.statusOpen : t.inventory.recalls.statusClosed;

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-gray-900"><ShieldAlert className="h-6 w-6 text-red-500" />{t.inventory.recalls.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.recalls.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => setShowCreate(true)} disabled={!effective}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.recalls.add}</Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !recalls || recalls.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.recalls.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.recalls.number}</th>
                    <th className="px-4 py-2">{t.inventory.recalls.batch}</th>
                    <th className="px-4 py-2">{t.inventory.recalls.class}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.recalls.affected}</th>
                    <th className="px-4 py-2">{t.inventory.recalls.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {recalls.map((r) => (
                    <tr key={r.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{r.recall_number}</td>
                      <td className="px-4 py-2 font-mono text-xs text-gray-600">{r.batch_number}</td>
                      <td className="px-4 py-2"><Badge variant={CLASS_VARIANT[r.recall_class] ?? "secondary"} className="text-[11px]">{r.recall_class.replace("_", " ").toUpperCase()}</Badge></td>
                      <td className="px-4 py-2 text-right tabular-nums text-gray-600">{r.affected_batch_count} · {r.affected_quantity}</td>
                      <td className="px-4 py-2"><Badge variant={r.status === "open" ? "warning" : "secondary"} className="text-[11px]">{statusLabel(r.status)}</Badge></td>
                      <td className="px-4 py-2">
                        <div className="flex items-center justify-end gap-1">
                          <Button size="sm" variant="outline" onClick={() => doTrace.mutate(r)}><Search className="mr-1 h-3.5 w-3.5" />{t.inventory.recalls.trace}</Button>
                          {r.status === "open" && <Button size="sm" variant="ghost" onClick={() => close.mutate(r.id)}><X className="mr-1 h-3.5 w-3.5" />{t.inventory.recalls.close}</Button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && effective && <CreateRecallForm hospitalId={effective} onDone={() => setShowCreate(false)} />}
      {trace && <TraceModal trace={trace} onClose={() => setTrace(null)} />}
    </div>
  );
}

export default function RecallsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <RecallsInner />
    </AdminGuard>
  );
}
