"use client";

/**
 * Inventory portal — Analytics (Phase 6).
 *
 * Read-only roll-up: stock value, ABC mix, value-by-category, fast/slow
 * movers, the daily at-risk digest, and CSV report exports.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, IndianRupee, Boxes, TrendingUp, TrendingDown, Download, AlertTriangle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, inventoryPortalApi } from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/utils/format";

function Kpi({ label, value }: { label: string; value: string | number }) {
  return (
    <Card><CardContent className="p-4"><div className="text-xl font-semibold text-gray-900">{value}</div><div className="text-xs text-gray-500">{label}</div></CardContent></Card>
  );
}

function AnalyticsInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState<string | undefined>(undefined);
  const { data: a, isLoading } = useQuery({ queryKey: ["inventory", "analytics", hospitalId], queryFn: () => inventoryPortalApi.analytics(hospitalId), refetchInterval: 60_000 });
  const { data: digest } = useQuery({ queryKey: ["inventory", "digest", hospitalId], queryFn: () => inventoryPortalApi.digest(hospitalId), refetchInterval: 60_000 });

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.analytics.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.analytics.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={hospitalId ?? ""} onChange={(e) => setHospitalId(e.target.value || undefined)}>
            <option value="">{t.inventory.allHospitals}</option>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <a href={inventoryPortalApi.valuationCsvUrl(hospitalId)} className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50"><Download className="h-4 w-4" />{t.inventory.analytics.exportValuation}</a>
          <a href={inventoryPortalApi.expiryCsvUrl(hospitalId)} className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50"><Download className="h-4 w-4" />{t.inventory.analytics.exportExpiry}</a>
        </div>
      </div>

      {isLoading || !a ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-20 w-full" />)}</div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Kpi label={t.inventory.analytics.totalValue} value={formatINR(a.total_stock_value_paise)} />
            <Kpi label={t.inventory.analytics.activeItems} value={a.active_items} />
            <Kpi label={t.inventory.analytics.lowStock} value={a.low_stock_count} />
            <Kpi label={t.inventory.analytics.stockOut} value={a.stock_out_count} />
            <Kpi label={t.inventory.analytics.nearExpiry} value={a.near_expiry_count} />
            <Kpi label={t.inventory.analytics.expired} value={a.expired_count} />
            <Kpi label={t.inventory.analytics.openRecalls} value={a.open_recalls} />
            <Kpi label={t.inventory.analytics.openExcursions} value={a.open_excursions} />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-sm"><Boxes className="mr-1.5 inline h-4 w-4 text-gray-400" />{t.inventory.analytics.byCategory}</CardTitle></CardHeader>
              <CardContent className="px-0 pb-2">
                {a.value_by_category.length === 0 ? <p className="px-4 py-2 text-xs text-gray-400">{t.inventory.analytics.noData}</p> : (
                  <table className="w-full text-sm"><tbody className="divide-y divide-gray-50">
                    {a.value_by_category.map((c) => (
                      <tr key={c.category}><td className="px-4 py-1.5 capitalize text-gray-700">{c.category}</td><td className="px-4 py-1.5 text-right tabular-nums text-gray-500">{c.item_count}</td><td className="px-4 py-1.5 text-right tabular-nums">{formatINR(c.value_paise)}</td></tr>
                    ))}
                  </tbody></table>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-sm"><IndianRupee className="mr-1.5 inline h-4 w-4 text-gray-400" />{t.inventory.analytics.abc}</CardTitle></CardHeader>
              <CardContent className="px-0 pb-2">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase text-gray-400"><tr><th className="px-4 py-1">{t.inventory.analytics.abcClass}</th><th className="px-4 py-1 text-right">{t.inventory.analytics.items}</th><th className="px-4 py-1 text-right">{t.inventory.analytics.value}</th></tr></thead>
                  <tbody className="divide-y divide-gray-50">
                    {a.abc.map((b) => (<tr key={b.abc_class}><td className="px-4 py-1.5 font-medium">{b.abc_class}</td><td className="px-4 py-1.5 text-right tabular-nums">{b.item_count}</td><td className="px-4 py-1.5 text-right tabular-nums">{formatINR(b.value_paise)}</td></tr>))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-sm"><TrendingUp className="mr-1.5 inline h-4 w-4 text-emerald-500" />{t.inventory.analytics.fastMovers}</CardTitle></CardHeader>
              <CardContent className="px-0 pb-2">
                {a.fast_movers.length === 0 ? <p className="px-4 py-2 text-xs text-gray-400">{t.inventory.analytics.noData}</p> : (
                  <table className="w-full text-sm"><tbody className="divide-y divide-gray-50">{a.fast_movers.map((m) => (<tr key={m.item_id}><td className="px-4 py-1.5 text-gray-700">{m.item_name_en}</td><td className="px-4 py-1.5 text-right tabular-nums">{m.out_qty} <span className="text-xs text-gray-400">{t.inventory.analytics.out90}</span></td></tr>))}</tbody></table>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-sm"><TrendingDown className="mr-1.5 inline h-4 w-4 text-amber-500" />{t.inventory.analytics.slowMovers}</CardTitle></CardHeader>
              <CardContent className="px-0 pb-2">
                {a.slow_movers.length === 0 ? <p className="px-4 py-2 text-xs text-gray-400">{t.inventory.analytics.noData}</p> : (
                  <table className="w-full text-sm"><tbody className="divide-y divide-gray-50">{a.slow_movers.map((m) => (<tr key={m.item_id}><td className="px-4 py-1.5 text-gray-700">{m.item_name_en}</td><td className="px-4 py-1.5 text-right tabular-nums">{m.out_qty} <span className="text-xs text-gray-400">{t.inventory.analytics.out90}</span></td></tr>))}</tbody></table>
                )}
              </CardContent>
            </Card>
          </div>

          {digest && (
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-sm"><AlertTriangle className="mr-1.5 inline h-4 w-4 text-amber-500" />{t.inventory.analytics.digest}</CardTitle></CardHeader>
              <CardContent className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <p className="mb-1 text-xs font-semibold uppercase text-gray-500">{t.inventory.analytics.lowStock} ({digest.low_stock_count})</p>
                  {digest.low_stock.slice(0, 8).map((r, i) => <div key={i} className="text-sm text-gray-700">{r.label} <span className="text-xs text-gray-400">· {r.detail}</span></div>)}
                </div>
                <div>
                  <p className="mb-1 text-xs font-semibold uppercase text-gray-500">{t.inventory.analytics.nearExpiry} ({digest.expiring_30_count})</p>
                  {digest.expiring_30.slice(0, 8).map((r, i) => <div key={i} className="text-sm text-gray-700">{r.label} <span className="text-xs text-gray-400">· {r.detail}</span></div>)}
                </div>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

export default function AnalyticsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <AnalyticsInner />
    </AdminGuard>
  );
}
