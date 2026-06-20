"use client";

/**
 * Inventory portal — Cold Chain (Phase 5).
 *
 * Log temperature excursions; a breach auto-quarantines the affected batch.
 * Resolve open excursions by releasing the batch back to stock or discarding.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Loader2, Snowflake, ThermometerSun } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, inventoryPortalApi, ApiError,
  type InventoryExcursionRow,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const STATUS_VARIANT: Record<string, "warning" | "success" | "destructive"> = {
  open: "warning", released: "success", discarded: "destructive",
};

function RecordForm({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: stores } = useQuery({ queryKey: ["inventory", "stores", hospitalId], queryFn: () => inventoryPortalApi.listStores(hospitalId), enabled: !!hospitalId });
  const [storeId, setStoreId] = useState("");
  const [batchId, setBatchId] = useState("");
  const [temperature, setTemperature] = useState("");
  const [breach, setBreach] = useState("high");
  const [duration, setDuration] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Cold-chain batches in the chosen store (cold-chain items only).
  const { data: batches } = useQuery({
    queryKey: ["inventory", "batches", { store: storeId, status: "active" }],
    queryFn: () => inventoryPortalApi.listBatches({ store_id: storeId, status: "active" }),
    enabled: !!storeId,
  });

  const create = useMutation({
    mutationFn: () => inventoryPortalApi.recordExcursion({
      hospital_id: hospitalId, store_id: storeId, batch_id: batchId || undefined,
      temperature_c: Number(temperature), breach_type: breach,
      duration_minutes: duration ? Number(duration) : undefined,
    }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["inventory"] }); onDone(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });
  const valid = storeId && temperature !== "";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-md">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.coldChain.add}</h2>
          <label className="text-sm">{t.inventory.coldChain.store}
            <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={storeId} onChange={(e) => { setStoreId(e.target.value); setBatchId(""); }}>
              <option value="">{t.inventory.coldChain.selectStore}</option>
              {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
            </select>
          </label>
          <label className="text-sm">{t.inventory.coldChain.batch}
            <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={batchId} onChange={(e) => setBatchId(e.target.value)} disabled={!storeId}>
              <option value="">{t.inventory.coldChain.selectBatch}</option>
              {(batches ?? []).map((b) => <option key={b.id} value={b.id}>{b.item_name_en} · {b.batch_number}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-3 gap-3">
            <label className="text-sm">{t.inventory.coldChain.temperature}
              <Input type="number" step="0.1" value={temperature} onChange={(e) => setTemperature(e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.coldChain.breach}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={breach} onChange={(e) => setBreach(e.target.value)}>
                <option value="high">{t.inventory.coldChain.breachHigh}</option>
                <option value="low">{t.inventory.coldChain.breachLow}</option>
              </select>
            </label>
            <label className="text-sm">{t.inventory.coldChain.duration}
              <Input type="number" min={0} value={duration} onChange={(e) => setDuration(e.target.value)} />
            </label>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={onDone} disabled={create.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); create.mutate(); }} disabled={!valid || create.isPending}>
              {create.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.coldChain.creating}</> : t.inventory.coldChain.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ExcursionActions({ exc }: { exc: InventoryExcursionRow }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["inventory"] });
  const release = useMutation({ mutationFn: () => inventoryPortalApi.resolveExcursion(exc.id, { action: "release" }), onSuccess: invalidate });
  const discard = useMutation({ mutationFn: () => inventoryPortalApi.resolveExcursion(exc.id, { action: "discard" }), onSuccess: invalidate });
  const busy = release.isPending || discard.isPending;
  if (exc.status !== "open") return null;
  return (
    <div className="flex items-center justify-end gap-1">
      <Button size="sm" variant="outline" disabled={busy} onClick={() => release.mutate()}>{t.inventory.coldChain.release}</Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => discard.mutate()}>{t.inventory.coldChain.discard}</Button>
    </div>
  );
}

function ColdChainInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [showCreate, setShowCreate] = useState(false);

  const { data: rows, isLoading } = useQuery({
    queryKey: ["inventory", "cold-chain", effective],
    queryFn: () => inventoryPortalApi.listColdChain({ hospital_id: effective }),
    enabled: !!effective,
  });
  const statusLabel = (s: string) => (t.inventory.coldChain as Record<string, string>)[`status${s.charAt(0).toUpperCase()}${s.slice(1)}`] ?? s;

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-gray-900"><Snowflake className="h-6 w-6 text-sky-500" />{t.inventory.coldChain.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.coldChain.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => setShowCreate(true)} disabled={!effective}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.coldChain.add}</Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !rows || rows.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.coldChain.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.coldChain.store}</th>
                    <th className="px-4 py-2">{t.inventory.coldChain.batch}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.coldChain.temperature}</th>
                    <th className="px-4 py-2">{t.inventory.coldChain.breach}</th>
                    <th className="px-4 py-2">{t.inventory.coldChain.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {rows.map((e) => (
                    <tr key={e.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 text-gray-700">{e.store_name_en}</td>
                      <td className="px-4 py-2 text-gray-600">{e.batch_number ? `${e.item_name_en ?? ""} · ${e.batch_number}` : "—"}</td>
                      <td className="px-4 py-2 text-right tabular-nums"><span className="inline-flex items-center gap-1">{e.breach_type === "high" ? <ThermometerSun className="h-3.5 w-3.5 text-red-500" /> : <Snowflake className="h-3.5 w-3.5 text-sky-500" />}{e.temperature_c}°C</span></td>
                      <td className="px-4 py-2 text-gray-600">{e.breach_type === "high" ? t.inventory.coldChain.high : t.inventory.coldChain.low}</td>
                      <td className="px-4 py-2"><Badge variant={STATUS_VARIANT[e.status] ?? "secondary"} className="text-[11px]">{statusLabel(e.status)}</Badge></td>
                      <td className="px-4 py-2"><ExcursionActions exc={e} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && effective && <RecordForm hospitalId={effective} onDone={() => setShowCreate(false)} />}
    </div>
  );
}

export default function ColdChainPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ColdChainInner />
    </AdminGuard>
  );
}
