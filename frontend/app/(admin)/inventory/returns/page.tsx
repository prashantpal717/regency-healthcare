"use client";

/**
 * Inventory portal — Vendor Returns (Phase 4).
 *
 * Return stock to a vendor (debit note); creating a return decrements stock
 * FEFO. List + create modal.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Trash2, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, inventoryPortalApi, ApiError } from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/utils/format";

const REASONS = ["damaged", "expired", "recall", "wrong_item", "excess", "other"] as const;
interface DraftLine { _key: string; item_id: string; quantity: number; }
const mkLine = (): DraftLine => ({ _key: Math.random().toString(36).slice(2), item_id: "", quantity: 1 });

function CreateReturnForm({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: stores } = useQuery({ queryKey: ["inventory", "stores", hospitalId], queryFn: () => inventoryPortalApi.listStores(hospitalId), enabled: !!hospitalId });
  const { data: vendors } = useQuery({ queryKey: ["inventory", "vendors", { active: true }], queryFn: () => inventoryPortalApi.listVendors({ active_only: true }) });
  const { data: items } = useQuery({ queryKey: ["inventory", "items", { all: true }], queryFn: () => inventoryPortalApi.listItems() });
  const [storeId, setStoreId] = useState("");
  const [vendorId, setVendorId] = useState("");
  const [reason, setReason] = useState("damaged");
  const [lines, setLines] = useState<DraftLine[]>([mkLine()]);
  const [error, setError] = useState<string | null>(null);

  const reasonLabel = (r: string) => (t.inventory.returns as Record<string, string>)[`reason${r.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join("")}`] ?? r;

  const create = useMutation({
    mutationFn: () => inventoryPortalApi.createReturn({
      hospital_id: hospitalId, store_id: storeId, vendor_id: vendorId || undefined, reason,
      lines: lines.filter((l) => l.item_id && l.quantity > 0).map(({ item_id, quantity }) => ({ item_id, quantity })),
    }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["inventory"] }); onDone(); },
    onError: (e) => setError(e instanceof ApiError ? (e.status === 400 ? t.inventory.returns.insufficient : e.message) : t.inventory.common.error),
  });
  const valid = storeId && lines.some((l) => l.item_id && l.quantity > 0);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-xl">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.returns.add}</h2>
          <div className="grid grid-cols-3 gap-3">
            <label className="text-sm">{t.inventory.returns.store}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={storeId} onChange={(e) => setStoreId(e.target.value)}>
                <option value="">{t.inventory.returns.selectStore}</option>
                {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.returns.vendor}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
                <option value="">{t.inventory.returns.selectVendor}</option>
                {(vendors ?? []).map((v) => <option key={v.id} value={v.id}>{v.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.returns.reason}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={reason} onChange={(e) => setReason(e.target.value)}>
                {REASONS.map((r) => <option key={r} value={r}>{reasonLabel(r)}</option>)}
              </select>
            </label>
          </div>
          <div className="space-y-2">
            {lines.map((l) => (
              <div key={l._key} className="flex items-center gap-2">
                <select className="h-9 flex-1 rounded-md border border-gray-300 bg-white px-2 text-sm" value={l.item_id}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, item_id: e.target.value } : x))}>
                  <option value="">{t.inventory.returns.pickItem}</option>
                  {(items ?? []).map((it) => <option key={it.id} value={it.id}>{it.name_en} ({it.item_code})</option>)}
                </select>
                <Input type="number" min={1} className="w-24" value={l.quantity}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, quantity: Number(e.target.value) } : x))} />
                <button onClick={() => setLines((ls) => ls.filter((x) => x._key !== l._key))} className="text-gray-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
              </div>
            ))}
            <Button variant="outline" size="sm" onClick={() => setLines((ls) => [...ls, mkLine()])}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.returns.addLine}</Button>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" onClick={onDone} disabled={create.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); create.mutate(); }} disabled={!valid || create.isPending}>
              {create.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.returns.creating}</> : t.inventory.returns.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ReturnsInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [showCreate, setShowCreate] = useState(false);

  const { data: returns, isLoading } = useQuery({
    queryKey: ["inventory", "returns", effective],
    queryFn: () => inventoryPortalApi.listReturns({ hospital_id: effective }),
    enabled: !!effective,
  });
  const reasonLabel = (r: string) => (t.inventory.returns as Record<string, string>)[`reason${r.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join("")}`] ?? r;

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.returns.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.returns.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => setShowCreate(true)} disabled={!effective}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.returns.add}</Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !returns || returns.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.returns.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.returns.number}</th>
                    <th className="px-4 py-2">{t.inventory.returns.store}</th>
                    <th className="px-4 py-2">{t.inventory.returns.vendor}</th>
                    <th className="px-4 py-2">{t.inventory.returns.reason}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.returns.lines}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.returns.total}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {returns.map((r) => (
                    <tr key={r.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{r.return_number}</td>
                      <td className="px-4 py-2 text-gray-700">{r.store_name_en}</td>
                      <td className="px-4 py-2 text-gray-600">{r.vendor_name_en ?? "—"}</td>
                      <td className="px-4 py-2"><Badge variant="secondary" className="text-[11px]">{reasonLabel(r.reason)}</Badge></td>
                      <td className="px-4 py-2 text-right tabular-nums">{r.line_count}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{formatINR(r.total_value_paise)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && effective && <CreateReturnForm hospitalId={effective} onDone={() => setShowCreate(false)} />}
    </div>
  );
}

export default function ReturnsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ReturnsInner />
    </AdminGuard>
  );
}
