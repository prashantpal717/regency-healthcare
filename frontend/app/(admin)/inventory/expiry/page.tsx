"use client";

/**
 * Inventory portal — Expiry Report (Phase 5).
 *
 * Active on-hand batches bucketed by expiry horizon (expired / ≤7 / ≤30 /
 * ≤90 days) — the tiered alert model. Read-only; FEFO order within each tier.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CalendarX2, Timer, Snowflake, Lock } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, inventoryPortalApi, type InventoryExpiryBatch } from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

function Tier({ title, tone, rows }: { title: string; tone: "danger" | "warning" | "default"; rows: InventoryExpiryBatch[] }) {
  const { t } = useI18n();
  const badge = tone === "danger" ? "destructive" : tone === "warning" ? "warning" : "secondary";
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-sm">{title}</CardTitle>
        <Badge variant={badge as "destructive" | "warning" | "secondary"}>{rows.length}</Badge>
      </CardHeader>
      <CardContent className="px-0 pb-2">
        {rows.length === 0 ? (
          <p className="px-4 py-3 text-xs text-gray-400">{t.inventory.expiry.none}</p>
        ) : (
          <div className="max-h-80 overflow-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase text-gray-400">
                <tr>
                  <th className="px-4 py-1">{t.inventory.expiry.item}</th>
                  <th className="px-4 py-1">{t.inventory.expiry.batch}</th>
                  <th className="px-4 py-1">{t.inventory.expiry.store}</th>
                  <th className="px-4 py-1 text-right">{t.inventory.expiry.qty}</th>
                  <th className="px-4 py-1 text-right">{t.inventory.expiry.days}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50">
                {rows.map((b) => (
                  <tr key={b.batch_id}>
                    <td className="px-4 py-1.5">
                      <span className="inline-flex items-center gap-1 font-medium text-gray-900">
                        {b.item_name_en}
                        {b.is_cold_chain && <Snowflake className="h-3 w-3 text-sky-500" />}
                        {b.is_controlled && <Lock className="h-3 w-3 text-amber-500" />}
                      </span>
                    </td>
                    <td className="px-4 py-1.5 font-mono text-xs text-gray-500">{b.batch_number}</td>
                    <td className="px-4 py-1.5 text-gray-600">{b.store_name_en}</td>
                    <td className="px-4 py-1.5 text-right tabular-nums">{b.quantity_available}</td>
                    <td className="px-4 py-1.5 text-right tabular-nums">
                      <span className={b.days_to_expiry < 0 ? "text-red-600" : b.days_to_expiry <= 7 ? "text-amber-600" : "text-gray-500"}>
                        {b.days_to_expiry < 0
                          ? t.inventory.expiry.daysAgo.replace("{days}", String(Math.abs(b.days_to_expiry)))
                          : t.inventory.expiry.daysLeft.replace("{days}", String(b.days_to_expiry))}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function ExpiryInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState<string | undefined>(undefined);
  const { data: report, isLoading } = useQuery({
    queryKey: ["inventory", "expiry-report", hospitalId],
    queryFn: () => inventoryPortalApi.expiryReport(hospitalId),
    refetchInterval: 60_000,
  });

  return (
    <div className="mx-auto max-w-7xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-gray-900"><Timer className="h-6 w-6 text-amber-500" />{t.inventory.expiry.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.expiry.subtitle}</p>
        </div>
        <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={hospitalId ?? ""} onChange={(e) => setHospitalId(e.target.value || undefined)}>
          <option value="">{t.inventory.allHospitals}</option>
          {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </select>
      </div>

      {isLoading || !report ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-56 w-full" />)}</div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Tier title={t.inventory.expiry.expired} tone="danger" rows={report.expired} />
          <Tier title={t.inventory.expiry.within7} tone="danger" rows={report.within_7} />
          <Tier title={t.inventory.expiry.within30} tone="warning" rows={report.within_30} />
          <Tier title={t.inventory.expiry.within90} tone="default" rows={report.within_90} />
        </div>
      )}
    </div>
  );
}

export default function ExpiryPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ExpiryInner />
    </AdminGuard>
  );
}
