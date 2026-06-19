"use client";

/**
 * Inventory portal — Cycle Count detail (Phase 3).
 *
 * Enter the physical count per batch (variance computed live), then
 * complete the count to write the adjustments back to stock. Read-only once
 * completed. Dynamic-route params are read synchronously (Next 14).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Loader2, CheckCircle2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { inventoryPortalApi, ApiError } from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

function CountDetailInner({ countId }: { countId: string }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const { data: count, isLoading } = useQuery({
    queryKey: ["inventory", "stock-counts", "detail", countId],
    queryFn: () => inventoryPortalApi.getStockCount(countId),
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["inventory", "stock-counts", "detail", countId] });

  const saveLine = useMutation({
    mutationFn: ({ lineId, qty }: { lineId: string; qty: number }) => inventoryPortalApi.updateCountLine(countId, lineId, { counted_qty: qty }),
    onSuccess: invalidate,
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });
  const complete = useMutation({
    mutationFn: () => inventoryPortalApi.completeStockCount(countId),
    onSuccess: () => { invalidate(); queryClient.invalidateQueries({ queryKey: ["inventory", "summary"] }); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });

  const editable = count?.status === "in_progress";

  return (
    <div className="mx-auto max-w-4xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory/counts" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.counts.back}</Link>

      {isLoading || !count ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="font-mono text-xl font-semibold text-gray-900">{count.count_number}</h1>
              <p className="text-sm text-gray-500">{count.store_name_en}</p>
            </div>
            <div className="flex items-center gap-3">
              <Badge variant={count.status === "completed" ? "success" : "default"}>
                {count.status === "in_progress" ? t.inventory.counts.inProgress : t.inventory.counts.completed}
              </Badge>
              {editable && (
                <Button onClick={() => { setError(null); complete.mutate(); }} disabled={complete.isPending}>
                  {complete.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.counts.completing}</> : <><CheckCircle2 className="mr-1.5 h-4 w-4" />{t.inventory.counts.complete}</>}
                </Button>
              )}
            </div>
          </div>

          {editable && <p className="text-xs text-gray-500">{t.inventory.counts.enterCounts}</p>}
          {error && <p className="text-sm text-red-600">{error}</p>}

          <Card>
            <CardContent className="p-0">
              {count.lines.length === 0 ? (
                <p className="p-8 text-center text-sm text-gray-400">{t.inventory.counts.noLines}</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                      <tr>
                        <th className="px-4 py-2">{t.inventory.counts.item}</th>
                        <th className="px-4 py-2">{t.inventory.counts.batch}</th>
                        <th className="px-4 py-2 text-right">{t.inventory.counts.systemQty}</th>
                        <th className="px-4 py-2 text-right">{t.inventory.counts.countedQty}</th>
                        <th className="px-4 py-2 text-right">{t.inventory.counts.variance}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-50">
                      {count.lines.map((l) => {
                        const draft = drafts[l.id];
                        const variance = l.variance;
                        return (
                          <tr key={l.id} className="hover:bg-gray-50">
                            <td className="px-4 py-2">
                              <div className="font-medium text-gray-900">{l.item_name_en}</div>
                              <div className="font-mono text-xs text-gray-500">{l.item_code}</div>
                            </td>
                            <td className="px-4 py-2 text-gray-600">{l.batch_number}</td>
                            <td className="px-4 py-2 text-right tabular-nums">{l.system_qty}</td>
                            <td className="px-4 py-2 text-right">
                              {editable ? (
                                <Input type="number" min={0} className="ml-auto w-24 text-right"
                                  defaultValue={l.counted_qty ?? ""}
                                  value={draft ?? (l.counted_qty != null ? String(l.counted_qty) : "")}
                                  onChange={(e) => setDrafts((d) => ({ ...d, [l.id]: e.target.value }))}
                                  onBlur={(e) => { const v = e.target.value; if (v !== "") saveLine.mutate({ lineId: l.id, qty: Number(v) }); }} />
                              ) : (
                                <span className="tabular-nums">{l.counted_qty ?? "—"}</span>
                              )}
                            </td>
                            <td className="px-4 py-2 text-right tabular-nums">
                              {variance == null ? "—" : (
                                <span className={variance === 0 ? "text-gray-500" : variance < 0 ? "text-red-600" : "text-emerald-600"}>
                                  {variance > 0 ? `+${variance}` : variance}
                                </span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}

export default function CountDetailPage({ params }: { params: { id: string } }) {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <CountDetailInner countId={params.id} />
    </AdminGuard>
  );
}
