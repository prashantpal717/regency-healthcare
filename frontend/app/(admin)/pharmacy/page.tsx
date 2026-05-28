"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Pill, Package, AlertTriangle, ClipboardCheck, Clock,
  CheckCircle, Loader2, RefreshCw, ChevronRight, User,
  Search, TrendingDown, ArchiveX, Timer, ShoppingCart,
  BarChart3, FileText, MonitorPlay, ClipboardList,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  pharmacyApi, pharmacyPortalApi,
  pharmacyMvpInventoryApi,
  type PharmacyInventoryItem, type PharmacyQueueItem,
  type PharmacyInventoryAlert, type PharmacyInventoryRow,
  type PharmacyInventorySummary, type PharmacyPurchaseRequestCreate,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import Link from "next/link";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
import { LaneQueueBoard } from "@/components/pharmacy/LaneQueueBoard";
import { cn } from "@/lib/utils";
import { formatDate } from "@/lib/utils/format";

const REFETCH_MS = 30_000;

function StatusBadge({ status }: { status: PharmacyInventoryItem["status"] }) {
  const { t } = useI18n();
  const map: Record<PharmacyInventoryItem["status"], { label: string; variant: "default" | "success" | "warning" | "destructive" }> = {
    ok:        { label: t.pharmacy.statusValues.ok,        variant: "success"     },
    low:       { label: t.pharmacy.statusValues.low,       variant: "warning"     },
    critical:  { label: t.pharmacy.statusValues.critical,  variant: "destructive" },
    expiring:  { label: t.pharmacy.statusValues.expiring,  variant: "warning"     },
  };
  const { label, variant } = map[status];
  return <Badge variant={variant} className="text-[11px]">{label}</Badge>;
}

function relativeTime(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  const min = Math.round(ms / 60000);
  if (min < 1)  return "just now";
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  if (hr < 24)  return `${hr}h ago`;
  return `${Math.round(hr / 24)}d ago`;
}

const FULFILLMENT_TRANSITIONS: Record<string, { next: string; label: string; color: string }> = {
  pending: { next: "dispensing", label: "Start Preparing", color: "bg-blue-600 hover:bg-blue-700" },
  dispensing: { next: "ready", label: "Mark Ready", color: "bg-green-600 hover:bg-green-700" },
  ready: { next: "collected", label: "Mark Collected", color: "bg-gray-600 hover:bg-gray-700" },
};

const FULFILLMENT_STATUS_CONFIG: Record<string, { label: string; variant: "default" | "secondary" | "destructive" | "outline" }> = {
  pending: { label: "Pending", variant: "secondary" },
  dispensing: { label: "Preparing", variant: "outline" },
  ready: { label: "Ready", variant: "default" },
  collected: { label: "Collected", variant: "secondary" },
};

function DispensingQueue() {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<string>("pending");
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const { data: queue, isLoading } = useQuery({
    queryKey: ["pharmacy-queue", statusFilter],
    queryFn: () => pharmacyPortalApi.queue(undefined, statusFilter === "all" ? undefined : statusFilter),
    refetchInterval: 15000,
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, newStatus }: { id: string; newStatus: string }) =>
      pharmacyPortalApi.updateFulfillment(id, newStatus),
    onMutate: ({ id }) => setUpdatingId(id),
    onSettled: () => {
      setUpdatingId(null);
      queryClient.invalidateQueries({ queryKey: ["pharmacy-queue"] });
    },
  });

  const filterTabs = [
    { key: "pending", label: "Pending" },
    { key: "dispensing", label: "Preparing" },
    { key: "ready", label: "Ready" },
    { key: "collected", label: "Collected" },
    { key: "all", label: "All" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit">
        {filterTabs.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setStatusFilter(key)}
            className={cn(
              "px-3 py-1.5 rounded-md text-xs font-medium transition-colors",
              statusFilter === key
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => <Skeleton key={i} className="h-20 rounded-lg" />)}
        </div>
      ) : !queue?.length ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Package className="h-12 w-12 mx-auto text-muted-foreground/50 mb-3" />
            <p className="text-muted-foreground">No prescriptions in this queue</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-2">
          {queue.map((item: PharmacyQueueItem) => {
            const sc = FULFILLMENT_STATUS_CONFIG[item.status] ?? { label: item.status, variant: "secondary" as const };
            const transition = FULFILLMENT_TRANSITIONS[item.status];
            return (
              <Card key={item.id} className="hover:shadow-sm transition-shadow">
                <CardContent className="py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="rounded-full bg-primary/10 p-2">
                        <Pill className="h-4 w-4 text-primary" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="font-medium text-sm truncate">
                            {item.patient_name ?? `Patient ${item.patient_id.slice(0, 8)}`}
                          </p>
                          <Badge variant={sc.variant} className="text-[10px] shrink-0">
                            {sc.label}
                          </Badge>
                        </div>
                        <div className="flex items-center gap-3 text-xs text-muted-foreground mt-0.5">
                          {item.doctor_name && (
                            <span className="flex items-center gap-1">
                              <User className="h-3 w-3" />
                              Dr. {item.doctor_name}
                            </span>
                          )}
                          <span className="flex items-center gap-1">
                            <Clock className="h-3 w-3" />
                            {formatDate(item.prescribed_at)}
                          </span>
                        </div>
                      </div>
                    </div>
                    {transition && (
                      <Button
                        size="sm"
                        className={cn("text-xs text-white shrink-0", transition.color)}
                        onClick={() => updateMutation.mutate({ id: item.id, newStatus: transition.next })}
                        disabled={updatingId === item.id}
                      >
                        {updatingId === item.id ? (
                          <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                        ) : (
                          <ChevronRight className="h-3 w-3 mr-1" />
                        )}
                        {transition.label}
                      </Button>
                    )}
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── B4 — Inventory Dashboard ───────────────────────────────────────────────

const INVENTORY_POLL_MS = 60_000; // 1-minute polling is enough for inventory

function InventoryStatusBadge({ status }: { status: PharmacyInventoryRow["status"] }) {
  const { t } = useI18n();
  const sm = t.pharmacyMvp.inventory;
  const map: Record<PharmacyInventoryRow["status"], { label: string; variant: "success" | "warning" | "destructive" | "secondary" }> = {
    ok:           { label: sm.statusValues.ok,           variant: "success"     },
    low:          { label: sm.statusValues.low,          variant: "warning"     },
    expiring:     { label: sm.statusValues.expiring,     variant: "warning"     },
    out_of_stock: { label: sm.statusValues.out_of_stock, variant: "destructive" },
  };
  const { label, variant } = map[status];
  return <Badge variant={variant} className="text-[10px]">{label}</Badge>;
}

function AlertKindChip({ kind }: { kind: PharmacyInventoryAlert["kind"] }) {
  const clz =
    kind === "out_of_stock"
      ? "bg-rose-100 text-rose-700 border-rose-200"
      : kind === "near_expiry"
        ? "bg-amber-100 text-amber-700 border-amber-200"
        : "bg-yellow-100 text-yellow-700 border-yellow-200";
  const label =
    kind === "out_of_stock" ? "Out of stock"
    : kind === "near_expiry" ? "Near expiry"
    : "Low stock";
  return (
    <span className={cn("text-[10px] font-semibold px-2 py-0.5 rounded border", clz)}>
      {label}
    </span>
  );
}

function PrModal({
  alert,
  hospitalId,
  onClose,
}: {
  alert: PharmacyInventoryAlert;
  hospitalId: string;
  onClose: () => void;
}) {
  const { t, isHindi } = useI18n();
  const sm = t.pharmacyMvp.inventory;
  const queryClient = useQueryClient();
  const [qty, setQty] = useState(String(alert.reorder_point * 2 || 50));
  const [reason, setReason] = useState("");

  const raiseMutation = useMutation({
    mutationFn: () => {
      const body: PharmacyPurchaseRequestCreate = {
        drug_id: alert.drug_id,
        hospital_id: hospitalId,
        quantity_requested: Number(qty),
        reason: reason.trim() || undefined,
      };
      return pharmacyMvpInventoryApi.raisePurchaseRequest(body);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "inventory", "alerts"] });
      onClose();
    },
  });

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <Card className="w-full max-w-sm shadow-2xl">
        <CardHeader className="pb-3">
          <CardTitle className={cn("text-base", isHindi && "font-hindi")}>{sm.prModalTitle}</CardTitle>
          <p className="text-xs text-muted-foreground font-mono">{alert.name_en} · {alert.strength}</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <label className="text-xs font-medium text-muted-foreground">{sm.prQuantity}</label>
            <Input
              type="number"
              min={1}
              value={qty}
              onChange={(e) => setQty(e.target.value)}
              className="h-9 mt-1"
            />
          </div>
          <div>
            <label className="text-xs font-medium text-muted-foreground">{sm.prReason}</label>
            <Input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={sm.prReason}
              className="h-9 mt-1"
            />
          </div>
          <div className="flex gap-2 pt-1">
            <Button
              className="flex-1"
              disabled={!qty || Number(qty) < 1 || raiseMutation.isPending}
              onClick={() => raiseMutation.mutate()}
            >
              {raiseMutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden />
              ) : (
                <ShoppingCart className="h-4 w-4 mr-1" aria-hidden />
              )}
              {raiseMutation.isPending ? sm.prSubmitting : sm.prSubmit}
            </Button>
            <Button variant="outline" onClick={onClose}>{t.pharmacyMvp.dispense.cancelKeep}</Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function InventoryDashboard() {
  const { t, isHindi } = useI18n();
  const sm = t.pharmacyMvp.inventory;
  const [searchQ, setSearchQ] = useState("");
  const [prTarget, setPrTarget] = useState<PharmacyInventoryAlert | null>(null);

  // Demo: use the first hospital. In production the pharmacist's
  // hospital_id would come from the JWT / staff profile.
  const hospitalId = undefined as string | undefined;

  const { data: summary, isLoading: summaryLoading } = useQuery({
    queryKey: ["pharmacy-mvp", "inventory", "summary", hospitalId],
    queryFn: () => pharmacyMvpInventoryApi.summary(hospitalId),
    refetchInterval: INVENTORY_POLL_MS,
  });

  const { data: alerts, isLoading: alertsLoading } = useQuery({
    queryKey: ["pharmacy-mvp", "inventory", "alerts", hospitalId],
    queryFn: () => pharmacyMvpInventoryApi.alerts(hospitalId, 20),
    refetchInterval: INVENTORY_POLL_MS,
  });

  const { data: rows, isLoading: rowsLoading } = useQuery({
    queryKey: ["pharmacy-mvp", "inventory", "search", hospitalId, searchQ],
    queryFn: () => pharmacyMvpInventoryApi.search(searchQ || undefined, hospitalId),
    refetchInterval: INVENTORY_POLL_MS,
  });

  const kpis: {
    key: keyof PharmacyInventorySummary;
    label: string;
    icon: React.ElementType;
    color: string;
  }[] = [
    { key: "sku_count",                label: sm.summaryCards.sku,         icon: Pill,         color: "text-primary"     },
    { key: "low_stock",                label: sm.summaryCards.lowStock,     icon: TrendingDown, color: "text-amber-600"   },
    { key: "near_expiry",              label: sm.summaryCards.nearExpiry,   icon: Timer,        color: "text-amber-600"   },
    { key: "out_of_stock",             label: sm.summaryCards.outOfStock,   icon: ArchiveX,     color: "text-rose-600"    },
    { key: "pending_purchase_requests",label: sm.summaryCards.pendingPrs,   icon: ShoppingCart, color: "text-blue-600"    },
  ];

  return (
    <div className="space-y-6">
      {/* PR modal */}
      {prTarget && (
        <PrModal
          alert={prTarget}
          hospitalId={hospitalId ?? ""}
          onClose={() => setPrTarget(null)}
        />
      )}

      {/* KPI cards */}
      <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-5">
        {kpis.map(({ key, label, icon: Icon, color }) => (
          <Card key={key} className="hover:shadow-sm transition-shadow">
            <CardContent className="p-4">
              <div className="flex items-center justify-between mb-2">
                <p className="text-[10px] font-semibold tracking-wider uppercase text-muted-foreground line-clamp-2">
                  {label}
                </p>
                <Icon className={cn("h-4 w-4 shrink-0", color)} aria-hidden />
              </div>
              {summaryLoading ? (
                <Skeleton className="h-8 w-12" />
              ) : (
                <p className="text-2xl sm:text-3xl font-bold tabular-nums">
                  {summary ? summary[key] : 0}
                </p>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Alerts feed (left, 4 cols) */}
        <Card className="lg:col-span-4">
          <CardHeader className="pb-3">
            <CardTitle className={cn("text-sm flex items-center gap-2", isHindi && "font-hindi")}>
              <AlertTriangle className="h-4 w-4 text-amber-500" aria-hidden />
              {sm.alertsTitle}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
            {alertsLoading && [1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
            {!alertsLoading && (!alerts || alerts.length === 0) && (
              <p className="text-xs text-muted-foreground text-center py-8">
                {sm.noAlerts}
              </p>
            )}
            {alerts?.map((a) => (
              <div
                key={`${a.drug_id}-${a.kind}`}
                className="rounded-lg border bg-card p-3 space-y-1.5 hover:shadow-sm transition-shadow"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-xs font-medium leading-tight">
                      {isHindi && a.name_hi ? a.name_hi : a.name_en}
                    </p>
                    <p className="text-[10px] text-muted-foreground font-mono">
                      {a.drug_code} · {a.strength}
                    </p>
                  </div>
                  <AlertKindChip kind={a.kind} />
                </div>
                <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
                  {a.kind === "near_expiry" && a.days_to_expiry != null && (
                    <span>
                      {a.days_to_expiry} {sm.daysLeft}
                      {a.batch_number && ` · ${a.batch_number}`}
                    </span>
                  )}
                  {a.kind !== "near_expiry" && (
                    <span>Avail: {a.available_qty} · Reorder: {a.reorder_point}</span>
                  )}
                </div>
                {a.actions.includes("raise_pr") && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 text-[11px] w-full"
                    onClick={() => setPrTarget(a)}
                  >
                    <ShoppingCart className="h-3 w-3 mr-1" aria-hidden />
                    {sm.actions.raisePr}
                  </Button>
                )}
              </div>
            ))}
          </CardContent>
        </Card>

        {/* Stock search table (right, 8 cols) */}
        <Card className="lg:col-span-8">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <CardTitle className={cn("text-sm flex items-center gap-2", isHindi && "font-hindi")}>
                <BarChart3 className="h-4 w-4 text-primary" aria-hidden />
                {sm.searchTitle}
              </CardTitle>
              <div className="relative flex-1 max-w-xs">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" aria-hidden />
                <Input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder={sm.searchPlaceholder}
                  className="h-8 pl-8 text-xs"
                />
              </div>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  <tr className="border-b">
                    <th className="text-left py-2 px-3 font-medium">{sm.columns.drug}</th>
                    <th className="text-left py-2 px-3 font-medium hidden md:table-cell">{sm.columns.strength}</th>
                    <th className="text-right py-2 px-3 font-medium">{sm.columns.available}</th>
                    <th className="text-right py-2 px-3 font-medium hidden lg:table-cell">{sm.columns.reserved}</th>
                    <th className="text-right py-2 px-3 font-medium hidden lg:table-cell">{sm.columns.reorderPoint}</th>
                    <th className="text-left py-2 px-3 font-medium hidden xl:table-cell">{sm.columns.earliestExpiry}</th>
                    <th className="text-center py-2 px-3 font-medium">{sm.columns.status}</th>
                  </tr>
                </thead>
                <tbody>
                  {rowsLoading && Array.from({ length: 6 }).map((_, i) => (
                    <tr key={i} className="border-b last:border-0">
                      {Array.from({ length: 7 }).map((_, j) => (
                        <td key={j} className="py-2 px-3"><Skeleton className="h-4 w-full" /></td>
                      ))}
                    </tr>
                  ))}
                  {!rowsLoading && (!rows || rows.length === 0) && (
                    <tr>
                      <td colSpan={7} className="py-10 text-center text-xs text-muted-foreground">
                        No results
                      </td>
                    </tr>
                  )}
                  {rows?.map((row: PharmacyInventoryRow) => (
                    <tr key={row.drug_id} className="border-b last:border-0 hover:bg-muted/30 transition-colors">
                      <td className="py-2.5 px-3">
                        <p className="font-medium text-sm leading-tight">
                          {isHindi && row.name_hi ? row.name_hi : row.name_en}
                        </p>
                        <p className="text-[10px] text-muted-foreground font-mono">{row.drug_code}</p>
                      </td>
                      <td className="py-2.5 px-3 text-xs text-muted-foreground hidden md:table-cell">
                        {row.strength} · {row.form}
                      </td>
                      <td className={cn(
                        "py-2.5 px-3 text-right tabular-nums font-semibold text-sm",
                        row.status === "out_of_stock" ? "text-rose-600"
                        : row.status === "low" ? "text-amber-600" : "",
                      )}>
                        {row.available_qty}
                      </td>
                      <td className="py-2.5 px-3 text-right text-xs text-muted-foreground tabular-nums hidden lg:table-cell">
                        {row.reserved_qty}
                      </td>
                      <td className="py-2.5 px-3 text-right text-xs text-muted-foreground tabular-nums hidden lg:table-cell">
                        {row.reorder_point}
                      </td>
                      <td className="py-2.5 px-3 text-xs text-muted-foreground hidden xl:table-cell">
                        {row.earliest_expiry ? formatDate(row.earliest_expiry) : "—"}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        <InventoryStatusBadge status={row.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function PharmacyInner() {
  const { t, isHindi } = useI18n();
  const queryClient = useQueryClient();
  const [fulfillingId, setFulfillingId] = useState<string | null>(null);
  // Default to the new "live" lane queue (B2 MVP). The legacy
  // "inventory" + "dispensing" tabs stay for backward compat / staff
  // who haven't migrated their muscle memory yet.
  const [activeTab, setActiveTab] = useState<"live" | "inventory" | "dispensing" | "smart-inventory">("live");

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["pharmacy", "summary"],
    queryFn: pharmacyApi.summary,
    refetchInterval: REFETCH_MS,
    staleTime: 0,
  });

  const fulfillMutation = useMutation({
    mutationFn: (id: string) => pharmacyApi.fulfillRefill(id),
    onMutate: (id) => setFulfillingId(id),
    onSettled: () => {
      setFulfillingId(null);
      queryClient.invalidateQueries({ queryKey: ["pharmacy", "summary"] });
    },
  });

  const showLoading = isLoading || !data;

  const KPIs = [
    { key: "sku_count",       icon: Package,         color: "text-primary"     },
    { key: "pending_refills", icon: ClipboardCheck,  color: "text-amber-600"   },
    { key: "dispensed_today", icon: CheckCircle,     color: "text-emerald-600" },
    { key: "low_stock",       icon: AlertTriangle,   color: "text-red-600"     },
    { key: "expiring_30d",    icon: Clock,           color: "text-amber-600"   },
  ] as const;

  return (
    <div className="space-y-6 sm:space-y-8">
      <PortalHeader portal="pharmacy" />

      {/* Title block */}
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-2xl">
          <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
            {t.pharmacy.eyebrow}
          </p>
          <h1 className={cn(
            "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
            isHindi && "font-hindi"
          )}>
            {t.pharmacy.title}
          </h1>
          <p className={cn(
            "text-sm sm:text-base text-muted-foreground mt-3 leading-relaxed",
            isHindi && "font-hindi"
          )}>
            {t.pharmacy.subtitle}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {/* Quick links to standalone B4 pages */}
          <Button variant="outline" size="sm" asChild>
            <Link href="/pharmacy/counter-display" target="_blank" rel="noopener noreferrer">
              <MonitorPlay className="h-3.5 w-3.5 mr-1" aria-hidden />
              TV Display
            </Link>
          </Button>
          <Button variant="outline" size="sm" asChild>
            <Link href="/pharmacy/audit">
              <ClipboardList className="h-3.5 w-3.5 mr-1" aria-hidden />
              {t.pharmacyMvp.audit.tabLabel}
            </Link>
          </Button>
          <Button
            variant="outline"
            size="icon"
            onClick={() => refetch()}
            disabled={isFetching}
            aria-label="Refresh"
          >
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </header>

      {/* KPI strip */}
      <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-5">
        {KPIs.map(({ key, icon: Icon, color }) => (
          <Card key={key} className="hover:shadow-sm transition-shadow">
            <CardContent className="p-4">
              <div className="flex items-center justify-between mb-2">
                <p className="text-[10px] sm:text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
                  {t.pharmacy.metrics[key]}
                </p>
                <Icon className={cn("h-4 w-4", color)} aria-hidden />
              </div>
              {showLoading ? (
                <Skeleton className="h-8 w-16" />
              ) : (
                <p className="text-2xl sm:text-3xl font-bold tabular-nums">
                  {data ? data[key] : 0}
                </p>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Tab switcher */}
      <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit flex-wrap">
        {(
          [
            { key: "live",            label: "Live Queue",       icon: MonitorPlay  },
            { key: "smart-inventory", label: t.pharmacyMvp.inventory.tabLabel, icon: BarChart3  },
            { key: "inventory",       label: "Refills",          icon: ClipboardCheck },
            { key: "dispensing",      label: "Legacy Queue",     icon: FileText     },
          ] as const
        ).map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={cn(
              "flex items-center gap-1.5 px-3 py-2 rounded-md text-sm font-medium transition-colors",
              activeTab === key
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden />
            {label}
          </button>
        ))}
      </div>

      {activeTab === "live" ? (
        <LaneQueueBoard />
      ) : activeTab === "smart-inventory" ? (
        <InventoryDashboard />
      ) : activeTab === "dispensing" ? (
        <DispensingQueue />
      ) : (
      <div className="grid gap-4 sm:gap-6 lg:grid-cols-3">
        {/* Inventory table — 2 cols */}
        <Card className="lg:col-span-2">
          <CardHeader className="pb-3">
            <CardTitle className={cn(
              "text-base flex items-center gap-2",
              isHindi && "font-hindi"
            )}>
              <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
                <Pill className="h-3.5 w-3.5 text-primary" aria-hidden />
              </span>
              {t.pharmacy.inventory}
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-xs text-muted-foreground uppercase tracking-wider">
                  <tr className="border-b">
                    <th className="text-left font-medium py-2 px-4">{t.pharmacy.name}</th>
                    <th className="text-left font-medium py-2 px-4 hidden md:table-cell">{t.pharmacy.category}</th>
                    <th className="text-right font-medium py-2 px-4">{t.pharmacy.stock}</th>
                    <th className="text-left font-medium py-2 px-4 hidden lg:table-cell">{t.pharmacy.expires}</th>
                    <th className="text-right font-medium py-2 px-4">{t.pharmacy.status}</th>
                  </tr>
                </thead>
                <tbody>
                  {showLoading ? (
                    Array.from({ length: 5 }).map((_, i) => (
                      <tr key={i} className="border-b last:border-0">
                        {Array.from({ length: 5 }).map((_, j) => (
                          <td key={j} className="py-3 px-4"><Skeleton className="h-4 w-full max-w-32" /></td>
                        ))}
                      </tr>
                    ))
                  ) : (
                    data?.inventory.map((item) => (
                      <tr key={item.id} className="border-b last:border-0 hover:bg-muted/40 transition-colors">
                        <td className="py-3 px-4 font-medium">{item.name}</td>
                        <td className="py-3 px-4 text-muted-foreground hidden md:table-cell">{item.category}</td>
                        <td className="py-3 px-4 text-right tabular-nums font-semibold">{item.stock.toLocaleString()}</td>
                        <td className="py-3 px-4 text-muted-foreground hidden lg:table-cell">{formatDate(item.expires)}</td>
                        <td className="py-3 px-4 text-right"><StatusBadge status={item.status} /></td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>

        {/* Refill queue */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className={cn(
              "text-base flex items-center gap-2",
              isHindi && "font-hindi"
            )}>
              <span className="h-7 w-7 rounded-lg bg-amber-100 flex items-center justify-center">
                <ClipboardCheck className="h-3.5 w-3.5 text-amber-600" aria-hidden />
              </span>
              {t.pharmacy.queue}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {showLoading ? (
              Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-16 rounded-lg" />
              ))
            ) : data?.refill_queue.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                {t.pharmacy.noRefills}
              </p>
            ) : (
              data?.refill_queue.map((req) => (
                <div
                  key={req.id}
                  className="flex flex-col gap-2 rounded-lg border p-3 transition-shadow hover:shadow-sm"
                >
                  <div>
                    <p className="font-medium text-sm">{req.patient}</p>
                    <p className="text-xs text-muted-foreground">{req.medication}</p>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] text-muted-foreground inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" aria-hidden />
                      {relativeTime(req.requested_at)}
                    </span>
                    <Button
                      size="sm"
                      onClick={() => fulfillMutation.mutate(req.id)}
                      disabled={fulfillingId === req.id}
                      className="h-7 text-[11px] px-2.5"
                    >
                      {fulfillingId === req.id ? (
                        <Loader2 className="h-3 w-3 mr-1 animate-spin" aria-hidden />
                      ) : (
                        <CheckCircle className="h-3 w-3 mr-1" aria-hidden />
                      )}
                      {t.pharmacy.fulfill}
                    </Button>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
      )}
    </div>
  );
}

export default function PharmacyPage() {
  return (
    <AdminGuard allow={["pharmacist", "admin"]} portal="pharmacy">
      <PharmacyInner />
    </AdminGuard>
  );
}
