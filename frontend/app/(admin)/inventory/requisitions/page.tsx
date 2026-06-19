"use client";

/**
 * Inventory portal — Purchase Requisitions (Phase 4).
 *
 * Intent to procure: raise → approve (SoD: approver ≠ raiser) → convert into
 * a draft PO for a chosen vendor. List with per-row actions + create modal.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Trash2, Loader2, Check, X, ArrowRightCircle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, inventoryPortalApi, ApiError,
  type InventoryRequisitionRow,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "success" | "warning" | "destructive"> = {
  pending: "warning", approved: "default", rejected: "destructive", converted: "success",
};

interface DraftLine { _key: string; item_id: string; quantity: number; }
const mkLine = (): DraftLine => ({ _key: Math.random().toString(36).slice(2), item_id: "", quantity: 1 });

function CreateReqForm({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: stores } = useQuery({ queryKey: ["inventory", "stores", hospitalId], queryFn: () => inventoryPortalApi.listStores(hospitalId), enabled: !!hospitalId });
  const { data: items } = useQuery({ queryKey: ["inventory", "items", { all: true }], queryFn: () => inventoryPortalApi.listItems() });
  const [storeId, setStoreId] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([mkLine()]);
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: () => inventoryPortalApi.createRequisition({
      hospital_id: hospitalId, store_id: storeId,
      lines: lines.filter((l) => l.item_id && l.quantity > 0).map(({ item_id, quantity }) => ({ item_id, quantity })),
    }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["inventory", "requisitions"] }); onDone(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });
  const valid = storeId && lines.some((l) => l.item_id && l.quantity > 0);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-xl">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.requisitions.add}</h2>
          <label className="text-sm">{t.inventory.requisitions.store}
            <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={storeId} onChange={(e) => setStoreId(e.target.value)}>
              <option value="">{t.inventory.requisitions.selectStore}</option>
              {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
            </select>
          </label>
          <div className="space-y-2">
            {lines.map((l) => (
              <div key={l._key} className="flex items-center gap-2">
                <select className="h-9 flex-1 rounded-md border border-gray-300 bg-white px-2 text-sm" value={l.item_id}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, item_id: e.target.value } : x))}>
                  <option value="">{t.inventory.requisitions.pickItem}</option>
                  {(items ?? []).map((it) => <option key={it.id} value={it.id}>{it.name_en} ({it.item_code})</option>)}
                </select>
                <Input type="number" min={1} className="w-24" value={l.quantity}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, quantity: Number(e.target.value) } : x))} />
                <button onClick={() => setLines((ls) => ls.filter((x) => x._key !== l._key))} className="text-gray-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
              </div>
            ))}
            <Button variant="outline" size="sm" onClick={() => setLines((ls) => [...ls, mkLine()])}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.requisitions.addLine}</Button>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" onClick={onDone} disabled={create.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); create.mutate(); }} disabled={!valid || create.isPending}>
              {create.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.requisitions.creating}</> : t.inventory.requisitions.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ConvertForm({ reqId, onDone }: { reqId: string; onDone: () => void }) {
  const { t } = useI18n();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: vendors } = useQuery({ queryKey: ["inventory", "vendors", { active: true }], queryFn: () => inventoryPortalApi.listVendors({ active_only: true }) });
  const [vendorId, setVendorId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const convert = useMutation({
    mutationFn: () => inventoryPortalApi.convertRequisition(reqId, { vendor_id: vendorId }),
    onSuccess: (po) => { queryClient.invalidateQueries({ queryKey: ["inventory"] }); router.push(`/inventory/purchase-orders`); void po; onDone(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-md">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.requisitions.convertTitle}</h2>
          <label className="text-sm">{t.inventory.purchaseOrders.vendor}
            <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
              <option value="">{t.inventory.requisitions.selectVendor}</option>
              {(vendors ?? []).map((v) => <option key={v.id} value={v.id}>{v.name_en}</option>)}
            </select>
          </label>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={onDone} disabled={convert.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); convert.mutate(); }} disabled={!vendorId || convert.isPending}>
              {convert.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.requisitions.converting}</> : t.inventory.requisitions.convert}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ReqActions({ req, onConvert }: { req: InventoryRequisitionRow; onConvert: (id: string) => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [err, setErr] = useState<string | null>(null);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["inventory"] });
  const onErr = (e: unknown) => setErr(e instanceof ApiError ? e.message : t.inventory.common.error);
  const approve = useMutation({ mutationFn: () => inventoryPortalApi.approveRequisition(req.id), onSuccess: invalidate, onError: onErr });
  const reject = useMutation({ mutationFn: () => inventoryPortalApi.rejectRequisition(req.id), onSuccess: invalidate, onError: onErr });
  const busy = approve.isPending || reject.isPending;
  return (
    <div className="flex items-center justify-end gap-1">
      {err && <span className="mr-1 text-xs text-red-600">{err}</span>}
      {req.status === "pending" && (
        <>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => approve.mutate()}><Check className="mr-1 h-3.5 w-3.5" />{t.inventory.requisitions.approve}</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => reject.mutate()}><X className="mr-1 h-3.5 w-3.5" />{t.inventory.requisitions.reject}</Button>
        </>
      )}
      {req.status === "approved" && <Button size="sm" disabled={busy} onClick={() => onConvert(req.id)}><ArrowRightCircle className="mr-1 h-3.5 w-3.5" />{t.inventory.requisitions.convert}</Button>}
    </div>
  );
}

function RequisitionsInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [showCreate, setShowCreate] = useState(false);
  const [convertId, setConvertId] = useState<string | null>(null);

  const { data: reqs, isLoading } = useQuery({
    queryKey: ["inventory", "requisitions", effective],
    queryFn: () => inventoryPortalApi.listRequisitions({ hospital_id: effective }),
    enabled: !!effective,
  });
  const statusLabel = useMemo(() => (s: string) => (t.inventory.requisitions as Record<string, string>)[`status${s.charAt(0).toUpperCase()}${s.slice(1)}`] ?? s, [t]);

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.requisitions.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.requisitions.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => setShowCreate(true)} disabled={!effective}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.requisitions.add}</Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !reqs || reqs.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.requisitions.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.requisitions.number}</th>
                    <th className="px-4 py-2">{t.inventory.requisitions.store}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.requisitions.lines}</th>
                    <th className="px-4 py-2">{t.inventory.requisitions.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {reqs.map((req) => (
                    <tr key={req.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{req.requisition_number}</td>
                      <td className="px-4 py-2 text-gray-700">{req.store_name_en}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{req.line_count}</td>
                      <td className="px-4 py-2"><Badge variant={STATUS_VARIANT[req.status] ?? "secondary"} className="text-[11px]">{statusLabel(req.status)}</Badge></td>
                      <td className="px-4 py-2"><ReqActions req={req} onConvert={setConvertId} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && effective && <CreateReqForm hospitalId={effective} onDone={() => setShowCreate(false)} />}
      {convertId && <ConvertForm reqId={convertId} onDone={() => setConvertId(null)} />}
    </div>
  );
}

export default function RequisitionsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <RequisitionsInner />
    </AdminGuard>
  );
}
