"use client";

/**
 * Inventory portal — AI Demand Forecasts (Phase 6, HITL).
 *
 * Generate AI-assisted reorder suggestions from recent outflow. Each is a
 * proposal: **accept** raises a draft requisition for review, **dismiss**
 * discards it — nothing is ordered automatically (root CLAUDE.md rule #2).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Sparkles, Loader2, Check, X, Info } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi, inventoryPortalApi, ApiError,
  type InventoryForecastRow,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const STATUS_VARIANT: Record<string, "warning" | "success" | "secondary"> = {
  pending: "warning", accepted: "success", dismissed: "secondary",
};

function ForecastActions({ row }: { row: InventoryForecastRow }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [err, setErr] = useState<string | null>(null);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["inventory"] });
  const onErr = (e: unknown) => setErr(e instanceof ApiError ? e.message : t.inventory.common.error);
  const accept = useMutation({ mutationFn: () => inventoryPortalApi.acceptForecast(row.id), onSuccess: invalidate, onError: onErr });
  const dismiss = useMutation({ mutationFn: () => inventoryPortalApi.dismissForecast(row.id), onSuccess: invalidate, onError: onErr });
  if (row.status !== "pending") return null;
  const busy = accept.isPending || dismiss.isPending;
  return (
    <div className="flex items-center justify-end gap-1">
      {err && <span className="mr-1 text-xs text-red-600">{err}</span>}
      <Button size="sm" disabled={busy} onClick={() => accept.mutate()}><Check className="mr-1 h-3.5 w-3.5" />{t.inventory.forecasts.accept}</Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => dismiss.mutate()}><X className="mr-1 h-3.5 w-3.5" />{t.inventory.forecasts.dismiss}</Button>
    </div>
  );
}

function ForecastsInner() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [briefing, setBriefing] = useState<string | null>(null);

  const { data: rows, isLoading } = useQuery({
    queryKey: ["inventory", "forecasts", effective],
    queryFn: () => inventoryPortalApi.listForecasts({ hospital_id: effective }),
    enabled: !!effective,
  });

  const generate = useMutation({
    mutationFn: () => inventoryPortalApi.generateForecasts(effective),
    onSuccess: (data) => { setBriefing(data.briefing); queryClient.invalidateQueries({ queryKey: ["inventory", "forecasts"] }); },
  });
  const statusLabel = (s: string) => (t.inventory.forecasts as Record<string, string>)[`status${s.charAt(0).toUpperCase()}${s.slice(1)}`] ?? s;

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-gray-900"><Sparkles className="h-6 w-6 text-violet-500" />{t.inventory.forecasts.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.forecasts.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => generate.mutate()} disabled={!effective || generate.isPending}>
            {generate.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.forecasts.generating}</> : <><Sparkles className="mr-1.5 h-4 w-4" />{t.inventory.forecasts.generate}</>}
          </Button>
        </div>
      </div>

      <div className="flex items-start gap-2 rounded-md bg-violet-50 p-3 text-xs text-violet-700">
        <Info className="mt-0.5 h-4 w-4 shrink-0" />{t.inventory.forecasts.hitlNote}
      </div>

      {briefing && (
        <Card><CardContent className="p-4">
          <p className="mb-1 text-xs font-semibold uppercase text-gray-500">{t.inventory.forecasts.briefing}</p>
          <p className="text-sm text-gray-800">{briefing}</p>
        </CardContent></Card>
      )}

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !rows || rows.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.forecasts.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.forecasts.item}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.forecasts.usage}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.forecasts.onHand}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.forecasts.suggested}</th>
                    <th className="px-4 py-2">{t.inventory.forecasts.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {rows.map((r) => (
                    <tr key={r.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2">
                        <div className="font-medium text-gray-900">{r.item_name_en}</div>
                        <div className="text-xs text-gray-500">{r.rationale}</div>
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">{r.total_out} <span className="text-xs text-gray-400">({r.avg_daily_use.toFixed(1)}{t.inventory.forecasts.perDay})</span></td>
                      <td className="px-4 py-2 text-right tabular-nums">{r.on_hand}</td>
                      <td className="px-4 py-2 text-right tabular-nums font-semibold">{r.suggested_order_qty}</td>
                      <td className="px-4 py-2"><Badge variant={STATUS_VARIANT[r.status] ?? "secondary"} className="text-[11px]">{statusLabel(r.status)}</Badge></td>
                      <td className="px-4 py-2"><ForecastActions row={r} /></td>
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

export default function ForecastsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ForecastsInner />
    </AdminGuard>
  );
}
