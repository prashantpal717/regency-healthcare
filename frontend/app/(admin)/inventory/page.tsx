"use client";

/**
 * Inventory portal — dashboard (Phase 1).
 *
 * The landing surface for the general (non-drug) supply chain: a top strip
 * of ~10 priority KPIs followed by the "at-risk zone" (low / out-of-stock /
 * near-expiry / expired) that the UX research flagged as the lead block.
 * Every at-risk row is a shortcut into the filtered Item Master.
 *
 * RBAC is enforced by <AdminGuard>; the backend reads are open + audit-aware
 * (see backend/app/routers/inventory_portal.py).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Boxes, IndianRupee, TrendingDown, ArchiveX, Timer, CalendarX2,
  ShieldAlert, Warehouse, AlertTriangle, ChevronRight, Package,
  Truck, PackagePlus, ArrowLeftRight, ClipboardList, FileText, ShoppingCart, Undo2,
  Snowflake, Lock, BarChart3, Sparkles,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi,
  inventoryPortalApi,
  ApiError,
  type InventoryAlertItem,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/utils/format";

const REFETCH_MS = 60_000; // inventory polls at 1 min (admin/CLAUDE.md)

function HospitalPicker({
  value,
  onChange,
}: {
  value: string | undefined;
  onChange: (v: string | undefined) => void;
}) {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({
    queryKey: ["hospitals", "list"],
    queryFn: () => hospitalsApi.list(),
    staleTime: 5 * 60_000,
  });
  return (
    <select
      className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm"
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value || undefined)}
    >
      <option value="">{t.inventory.allHospitals}</option>
      {(hospitals ?? []).map((h) => (
        <option key={h.id} value={h.id}>
          {h.name}
        </option>
      ))}
    </select>
  );
}

function KpiCard({
  icon,
  label,
  value,
  tone = "default",
}: {
  icon: React.ReactNode;
  label: string;
  value: string | number;
  tone?: "default" | "warning" | "danger" | "success";
}) {
  const toneCls = {
    default: "text-gray-900",
    warning: "text-amber-600",
    danger: "text-red-600",
    success: "text-emerald-600",
  }[tone];
  return (
    <Card>
      <CardContent className="flex items-center gap-3 p-4">
        <div className="text-gray-400">{icon}</div>
        <div>
          <div className={`text-xl font-semibold ${toneCls}`}>{value}</div>
          <div className="text-xs text-gray-500">{label}</div>
        </div>
      </CardContent>
    </Card>
  );
}

function AlertRow({ alert }: { alert: InventoryAlertItem }) {
  const { t } = useI18n();
  const isExpiry = alert.alert_type === "near_expiry" || alert.alert_type === "expired";
  const days = alert.days_to_expiry ?? 0;
  return (
    <Link
      href={`/inventory/items?search=${encodeURIComponent(alert.item_code)}`}
      className="flex items-center justify-between gap-3 rounded-md px-3 py-2 hover:bg-gray-50"
    >
      <div className="min-w-0">
        <div className="truncate text-sm font-medium text-gray-900">
          {alert.item_name_en}
        </div>
        <div className="truncate text-xs text-gray-500">
          {alert.item_code}
          {isExpiry && alert.batch_number ? (
            <>
              {" · "}
              {t.inventory.alerts.batch} {alert.batch_number}
              {alert.store_name_en ? ` · ${alert.store_name_en}` : ""}
            </>
          ) : (
            <>
              {" · "}
              {t.inventory.alerts.onHand} {alert.on_hand} · {t.inventory.alerts.reorderAt}{" "}
              {alert.reorder_point}
            </>
          )}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {isExpiry && (
          <span className="text-xs text-gray-500">
            {days < 0
              ? t.inventory.alerts.expiredAgo.replace("{days}", String(Math.abs(days)))
              : t.inventory.alerts.expiresIn.replace("{days}", String(days))}
          </span>
        )}
        <ChevronRight className="h-4 w-4 text-gray-300" />
      </div>
    </Link>
  );
}

function AlertColumn({
  title,
  tone,
  alerts,
}: {
  title: string;
  tone: "warning" | "danger";
  alerts: InventoryAlertItem[];
}) {
  const { t } = useI18n();
  const badgeVariant = tone === "danger" ? "destructive" : "warning";
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-sm">{title}</CardTitle>
        <Badge variant={badgeVariant as "destructive" | "warning"}>{alerts.length}</Badge>
      </CardHeader>
      <CardContent className="px-2 pb-2">
        {alerts.length === 0 ? (
          <p className="px-3 py-4 text-xs text-gray-400">{t.inventory.alerts.none}</p>
        ) : (
          <div className="max-h-72 divide-y divide-gray-50 overflow-auto">
            {alerts.slice(0, 25).map((a, i) => (
              <AlertRow key={`${a.item_id}-${a.batch_number ?? i}`} alert={a} />
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function InventoryDashboardInner() {
  const { t } = useI18n();
  const [hospitalId, setHospitalId] = useState<string | undefined>(undefined);

  const { data: summary, isLoading: loadingSummary, isError: summaryFailed, error: summaryError } = useQuery({
    queryKey: ["inventory", "summary", hospitalId],
    queryFn: () => inventoryPortalApi.summary(hospitalId),
    refetchInterval: REFETCH_MS,
  });

  const { data: alerts, isLoading: loadingAlerts, isError: alertsFailed } = useQuery({
    queryKey: ["inventory", "alerts", hospitalId],
    queryFn: () => inventoryPortalApi.alerts(hospitalId),
    refetchInterval: REFETCH_MS,
  });

  // Surface a failing backend instead of spinning skeletons forever.
  const failed = summaryFailed || alertsFailed;
  const errDetail = summaryError instanceof ApiError ? `${summaryError.status}: ${summaryError.message}` : null;

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <HospitalPicker value={hospitalId} onChange={setHospitalId} />
          <Link href="/inventory/items" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Package className="h-4 w-4" />{t.inventory.nav.items}
          </Link>
          <Link href="/inventory/vendors" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Truck className="h-4 w-4" />{t.inventory.nav.vendors}
          </Link>
          <Link href="/inventory/indents" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <ArrowLeftRight className="h-4 w-4" />{t.inventory.nav.indents}
          </Link>
          <Link href="/inventory/counts" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <ClipboardList className="h-4 w-4" />{t.inventory.nav.counts}
          </Link>
          <Link href="/inventory/requisitions" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <FileText className="h-4 w-4" />{t.inventory.nav.requisitions}
          </Link>
          <Link href="/inventory/purchase-orders" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <ShoppingCart className="h-4 w-4" />{t.inventory.nav.purchaseOrders}
          </Link>
          <Link href="/inventory/returns" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Undo2 className="h-4 w-4" />{t.inventory.nav.returns}
          </Link>
          <Link href="/inventory/expiry" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Timer className="h-4 w-4" />{t.inventory.nav.expiry}
          </Link>
          <Link href="/inventory/recalls" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <ShieldAlert className="h-4 w-4" />{t.inventory.nav.recalls}
          </Link>
          <Link href="/inventory/cold-chain" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Snowflake className="h-4 w-4" />{t.inventory.nav.coldChain}
          </Link>
          <Link href="/inventory/controlled" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Lock className="h-4 w-4" />{t.inventory.nav.controlled}
          </Link>
          <Link href="/inventory/analytics" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <BarChart3 className="h-4 w-4" />{t.inventory.nav.analytics}
          </Link>
          <Link href="/inventory/forecasts" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-gray-300 px-3 text-sm font-medium text-gray-700 hover:bg-gray-50">
            <Sparkles className="h-4 w-4" />{t.inventory.nav.forecasts}
          </Link>
          <Link href="/inventory/receive" className="inline-flex h-9 items-center gap-1.5 rounded-md bg-gray-900 px-3 text-sm font-medium text-white hover:bg-gray-800">
            <PackagePlus className="h-4 w-4" />{t.inventory.nav.receive}
          </Link>
        </div>
      </div>

      {/* Load failure — don't masquerade a broken backend as "loading". */}
      {failed && (
        <Card className="border-red-200 bg-red-50">
          <CardContent className="flex items-start gap-2 p-4 text-sm text-red-700">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-medium">{t.inventory.loadError}</p>
              <p className="text-xs text-red-600">
                {t.inventory.loadErrorHint}{errDetail ? ` — ${errDetail}` : ""}
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* KPI strip */}
      {!failed && (loadingSummary || !summary) ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {Array.from({ length: 10 }).map((_, i) => (
            <Skeleton key={i} className="h-20 w-full" />
          ))}
        </div>
      ) : summary ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <KpiCard icon={<Boxes className="h-5 w-5" />} label={t.inventory.summary.totalItems} value={summary.total_items} />
          <KpiCard icon={<Package className="h-5 w-5" />} label={t.inventory.summary.activeItems} value={summary.active_items} />
          <KpiCard icon={<IndianRupee className="h-5 w-5" />} label={t.inventory.summary.stockValue} value={formatINR(summary.total_stock_value_paise)} />
          <KpiCard icon={<Warehouse className="h-5 w-5" />} label={t.inventory.summary.stores} value={summary.store_count} />
          <KpiCard icon={<TrendingDown className="h-5 w-5" />} label={t.inventory.summary.lowStock} value={summary.low_stock_count} tone={summary.low_stock_count ? "warning" : "default"} />
          <KpiCard icon={<ArchiveX className="h-5 w-5" />} label={t.inventory.summary.outOfStock} value={summary.out_of_stock_count} tone={summary.out_of_stock_count ? "danger" : "default"} />
          <KpiCard icon={<Timer className="h-5 w-5" />} label={t.inventory.summary.nearExpiry} value={summary.near_expiry_count} tone={summary.near_expiry_count ? "warning" : "default"} />
          <KpiCard icon={<CalendarX2 className="h-5 w-5" />} label={t.inventory.summary.expired} value={summary.expired_count} tone={summary.expired_count ? "danger" : "default"} />
          <KpiCard icon={<ShieldAlert className="h-5 w-5" />} label={t.inventory.summary.quarantined} value={summary.quarantined_count} tone={summary.quarantined_count ? "warning" : "default"} />
        </div>
      ) : null}

      {/* At-risk zone — hidden on load failure (banner shown above). */}
      {!failed && (
      <div>
        <div className="mb-2 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-amber-500" />
          <h2 className="text-sm font-semibold text-gray-900">{t.inventory.alerts.title}</h2>
          <span className="text-xs text-gray-400">{t.inventory.alerts.subtitle}</span>
        </div>
        {loadingAlerts || !alerts ? (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-48 w-full" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <AlertColumn title={t.inventory.alerts.outOfStock} tone="danger" alerts={alerts.out_of_stock} />
            <AlertColumn title={t.inventory.alerts.expired} tone="danger" alerts={alerts.expired} />
            <AlertColumn title={t.inventory.alerts.lowStock} tone="warning" alerts={alerts.low_stock} />
            <AlertColumn title={t.inventory.alerts.nearExpiry} tone="warning" alerts={alerts.near_expiry} />
          </div>
        )}
      </div>
      )}
    </div>
  );
}

export default function InventoryDashboardPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <InventoryDashboardInner />
    </AdminGuard>
  );
}
