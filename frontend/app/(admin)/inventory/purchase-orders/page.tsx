"use client";

/**
 * Inventory portal — Purchase Orders (Phase 4).
 *
 * Order stock from vendors and track receipt. Create POs (optionally seeded
 * from reorder suggestions), then approve (SoD: approver ≠ raiser) → send.
 * Receiving against a PO (the GRN screen with a PO selected) bumps received
 * quantities and status. Per-row lifecycle actions; create modal with a
 * "suggest reorder" picker.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Trash2, Loader2, Check, Send, Ban, Sparkles } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, inventoryPortalApi, ApiError,
  type InventoryPoRow,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/utils/format";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "success" | "warning" | "destructive"> = {
  draft: "secondary", approved: "default", sent: "warning",
  partially_received: "warning", received: "success", cancelled: "destructive",
};

interface DraftLine { _key: string; item_id: string; quantity_ordered: number; unit_cost_paise?: number; }
const mkLine = (over: Partial<DraftLine> = {}): DraftLine => ({ _key: Math.random().toString(36).slice(2), item_id: "", quantity_ordered: 1, ...over });

function CreatePoForm({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: stores } = useQuery({ queryKey: ["inventory", "stores", hospitalId], queryFn: () => inventoryPortalApi.listStores(hospitalId), enabled: !!hospitalId });
  const { data: vendors } = useQuery({ queryKey: ["inventory", "vendors", { active: true }], queryFn: () => inventoryPortalApi.listVendors({ active_only: true }) });
  const { data: items } = useQuery({ queryKey: ["inventory", "items", { all: true }], queryFn: () => inventoryPortalApi.listItems() });
  const { data: suggestions } = useQuery({ queryKey: ["inventory", "reorder", hospitalId], queryFn: () => inventoryPortalApi.reorderSuggestions(hospitalId), enabled: !!hospitalId });

  const [vendorId, setVendorId] = useState("");
  const [storeId, setStoreId] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([mkLine()]);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [showSuggest, setShowSuggest] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: () => inventoryPortalApi.createPurchaseOrder({
      hospital_id: hospitalId, store_id: storeId, vendor_id: vendorId,
      lines: lines.filter((l) => l.item_id && l.quantity_ordered > 0)
        .map(({ item_id, quantity_ordered, unit_cost_paise }) => ({ item_id, quantity_ordered, unit_cost_paise })),
    }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["inventory", "purchase-orders"] }); onDone(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });

  const addSelected = () => {
    const add = (suggestions ?? []).filter((s) => picked[s.item_id]).map((s) => mkLine({ item_id: s.item_id, quantity_ordered: s.suggested_qty }));
    setLines((ls) => [...ls.filter((l) => l.item_id), ...add]);
    setPicked({});
    setShowSuggest(false);
  };

  const validLines = lines.filter((l) => l.item_id && l.quantity_ordered > 0);
  const valid = vendorId && storeId && validLines.length > 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-2xl">
        <CardContent className="max-h-[85vh] space-y-3 overflow-auto p-5">
          <h2 className="text-lg font-semibold">{t.inventory.purchaseOrders.add}</h2>
          <div className="grid grid-cols-2 gap-3">
            <label className="text-sm">{t.inventory.purchaseOrders.vendor}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
                <option value="">{t.inventory.purchaseOrders.selectVendor}</option>
                {(vendors ?? []).map((v) => <option key={v.id} value={v.id}>{v.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.purchaseOrders.store}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={storeId} onChange={(e) => setStoreId(e.target.value)}>
                <option value="">{t.inventory.purchaseOrders.selectStore}</option>
                {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
              </select>
            </label>
          </div>

          <Button variant="outline" size="sm" onClick={() => setShowSuggest((v) => !v)}><Sparkles className="mr-1.5 h-4 w-4" />{t.inventory.purchaseOrders.suggest}</Button>
          {showSuggest && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
              <p className="mb-2 text-xs text-amber-700">{t.inventory.purchaseOrders.suggestNote}</p>
              <div className="max-h-48 space-y-1 overflow-auto">
                {(suggestions ?? []).length === 0 ? <p className="text-xs text-gray-500">—</p> : (suggestions ?? []).map((s) => (
                  <label key={s.item_id} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={!!picked[s.item_id]} onChange={(e) => setPicked((p) => ({ ...p, [s.item_id]: e.target.checked }))} />
                    <span className="flex-1">{s.item_name_en} <span className="text-xs text-gray-400">({s.item_code})</span></span>
                    <span className="text-xs text-gray-500">{t.inventory.purchaseOrders.onHand} {s.on_hand} · +{s.suggested_qty}</span>
                    {s.has_open_po && <Badge variant="secondary" className="text-[10px]">{t.inventory.purchaseOrders.openPo}</Badge>}
                  </label>
                ))}
              </div>
              <Button size="sm" className="mt-2" onClick={addSelected}>{t.inventory.purchaseOrders.addSelected}</Button>
            </div>
          )}

          <div className="space-y-2">
            {lines.map((l) => (
              <div key={l._key} className="flex items-center gap-2">
                <select className="h-9 flex-1 rounded-md border border-gray-300 bg-white px-2 text-sm" value={l.item_id}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, item_id: e.target.value } : x))}>
                  <option value="">{t.inventory.purchaseOrders.pickItem}</option>
                  {(items ?? []).map((it) => <option key={it.id} value={it.id}>{it.name_en} ({it.item_code})</option>)}
                </select>
                <Input type="number" min={1} className="w-20" value={l.quantity_ordered}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, quantity_ordered: Number(e.target.value) } : x))} />
                <Input type="number" min={0} step="0.01" className="w-28" placeholder={t.inventory.purchaseOrders.unitCost}
                  value={l.unit_cost_paise != null ? l.unit_cost_paise / 100 : ""}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, unit_cost_paise: e.target.value ? Math.round(Number(e.target.value) * 100) : undefined } : x))} />
                <button onClick={() => setLines((ls) => ls.filter((x) => x._key !== l._key))} className="text-gray-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
              </div>
            ))}
            <Button variant="outline" size="sm" onClick={() => setLines((ls) => [...ls, mkLine()])}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.purchaseOrders.addLine}</Button>
          </div>

          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" onClick={onDone} disabled={create.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); create.mutate(); }} disabled={!valid || create.isPending}>
              {create.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.purchaseOrders.creating}</> : t.inventory.purchaseOrders.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function PoActions({ po }: { po: InventoryPoRow }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [err, setErr] = useState<string | null>(null);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["inventory"] });
  const onErr = (e: unknown) => setErr(e instanceof ApiError ? e.message : t.inventory.common.error);
  const approve = useMutation({ mutationFn: () => inventoryPortalApi.approvePurchaseOrder(po.id), onSuccess: invalidate, onError: onErr });
  const send = useMutation({ mutationFn: () => inventoryPortalApi.sendPurchaseOrder(po.id), onSuccess: invalidate, onError: onErr });
  const cancel = useMutation({ mutationFn: () => inventoryPortalApi.cancelPurchaseOrder(po.id), onSuccess: invalidate, onError: onErr });
  const busy = approve.isPending || send.isPending || cancel.isPending;
  return (
    <div className="flex items-center justify-end gap-1">
      {err && <span className="mr-1 text-xs text-red-600">{err}</span>}
      {po.status === "draft" && <Button size="sm" variant="outline" disabled={busy} onClick={() => approve.mutate()}><Check className="mr-1 h-3.5 w-3.5" />{t.inventory.purchaseOrders.approve}</Button>}
      {po.status === "approved" && <Button size="sm" disabled={busy} onClick={() => send.mutate()}><Send className="mr-1 h-3.5 w-3.5" />{t.inventory.purchaseOrders.send}</Button>}
      {["draft", "approved", "sent", "partially_received"].includes(po.status) && <Button size="sm" variant="ghost" disabled={busy} onClick={() => cancel.mutate()}><Ban className="mr-1 h-3.5 w-3.5" />{t.inventory.purchaseOrders.cancel}</Button>}
    </div>
  );
}

function PurchaseOrdersInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [showCreate, setShowCreate] = useState(false);

  const { data: pos, isLoading } = useQuery({
    queryKey: ["inventory", "purchase-orders", effective],
    queryFn: () => inventoryPortalApi.listPurchaseOrders({ hospital_id: effective }),
    enabled: !!effective,
  });
  const statusLabel = useMemo(() => (s: string) => {
    const key = "status" + s.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join("");
    return (t.inventory.purchaseOrders as Record<string, string>)[key] ?? s;
  }, [t]);

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.purchaseOrders.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.purchaseOrders.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => setShowCreate(true)} disabled={!effective}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.purchaseOrders.add}</Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !pos || pos.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.purchaseOrders.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.purchaseOrders.number}</th>
                    <th className="px-4 py-2">{t.inventory.purchaseOrders.vendor}</th>
                    <th className="px-4 py-2">{t.inventory.purchaseOrders.store}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.purchaseOrders.lines}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.purchaseOrders.total}</th>
                    <th className="px-4 py-2">{t.inventory.purchaseOrders.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {pos.map((po) => (
                    <tr key={po.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{po.po_number}</td>
                      <td className="px-4 py-2 text-gray-700">{po.vendor_name_en}</td>
                      <td className="px-4 py-2 text-gray-600">{po.store_name_en}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{po.line_count}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{formatINR(po.total_value_paise)}</td>
                      <td className="px-4 py-2"><Badge variant={STATUS_VARIANT[po.status] ?? "secondary"} className="text-[11px]">{statusLabel(po.status)}</Badge></td>
                      <td className="px-4 py-2"><PoActions po={po} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && effective && <CreatePoForm hospitalId={effective} onDone={() => setShowCreate(false)} />}
    </div>
  );
}

export default function PurchaseOrdersPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <PurchaseOrdersInner />
    </AdminGuard>
  );
}
