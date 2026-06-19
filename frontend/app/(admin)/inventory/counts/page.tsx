"use client";

/**
 * Inventory portal — Cycle Counts list (Phase 3).
 *
 * Open a count for a store (snapshots its active batches), then drill into
 * the detail page to enter physical counts and reconcile variances.
 */

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Loader2, ClipboardList } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, inventoryPortalApi, ApiError } from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "success"> = {
  in_progress: "default", completed: "success", cancelled: "secondary",
};

function CountsInner() {
  const { t } = useI18n();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [storeId, setStoreId] = useState("");
  const [error, setError] = useState<string | null>(null);

  const { data: stores } = useQuery({ queryKey: ["inventory", "stores", effective], queryFn: () => inventoryPortalApi.listStores(effective), enabled: !!effective });
  const { data: counts, isLoading } = useQuery({
    queryKey: ["inventory", "stock-counts", effective],
    queryFn: () => inventoryPortalApi.listStockCounts({ hospital_id: effective }),
    enabled: !!effective,
  });

  const create = useMutation({
    mutationFn: () => inventoryPortalApi.createStockCount({ hospital_id: effective, store_id: storeId }),
    onSuccess: (res) => { queryClient.invalidateQueries({ queryKey: ["inventory", "stock-counts"] }); router.push(`/inventory/counts/${res.id}`); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });

  const statusLabel = (s: string) => (t.inventory.counts as Record<string, string>)[s === "in_progress" ? "inProgress" : s] ?? s;

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div>
        <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.counts.title}</h1>
        <p className="text-sm text-gray-500">{t.inventory.counts.subtitle}</p>
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3 p-4">
          <label className="text-sm">{t.inventory.allHospitals}
            <select className="mt-1 block h-9 rounded-md border border-gray-300 bg-white px-2 text-sm" value={effective} onChange={(e) => { setHospitalId(e.target.value); setStoreId(""); }}>
              {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
            </select>
          </label>
          <label className="text-sm">{t.inventory.counts.store}
            <select className="mt-1 block h-9 rounded-md border border-gray-300 bg-white px-2 text-sm" value={storeId} onChange={(e) => setStoreId(e.target.value)}>
              <option value="">{t.inventory.counts.selectStore}</option>
              {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
            </select>
          </label>
          <Button onClick={() => { setError(null); create.mutate(); }} disabled={!storeId || create.isPending}>
            {create.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.counts.starting}</> : <><Plus className="mr-1.5 h-4 w-4" />{t.inventory.counts.start}</>}
          </Button>
          {error && <span className="text-sm text-red-600">{error}</span>}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !counts || counts.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.counts.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.counts.number}</th>
                    <th className="px-4 py-2">{t.inventory.counts.store}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.counts.lines}</th>
                    <th className="px-4 py-2">{t.inventory.counts.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {counts.map((c) => (
                    <tr key={c.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{c.count_number}</td>
                      <td className="px-4 py-2 text-gray-700">{c.store_name_en}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{c.line_count}</td>
                      <td className="px-4 py-2"><Badge variant={STATUS_VARIANT[c.status] ?? "secondary"} className="text-[11px]">{statusLabel(c.status)}</Badge></td>
                      <td className="px-4 py-2 text-right">
                        <Link href={`/inventory/counts/${c.id}`} className="inline-flex items-center gap-1 text-sm font-medium text-gray-900 hover:underline">
                          <ClipboardList className="h-4 w-4" />{t.inventory.counts.title}
                        </Link>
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

export default function CountsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <CountsInner />
    </AdminGuard>
  );
}
