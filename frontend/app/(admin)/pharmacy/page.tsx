"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Pill, Package, AlertTriangle, ClipboardCheck, Clock,
  CheckCircle, Loader2, RefreshCw, ChevronRight, User,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { pharmacyApi, pharmacyPortalApi, type PharmacyInventoryItem, type PharmacyQueueItem } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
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

function PharmacyInner() {
  const { t, isHindi } = useI18n();
  const queryClient = useQueryClient();
  const [fulfillingId, setFulfillingId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"inventory" | "dispensing">("inventory");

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
        <Button
          variant="outline"
          size="icon"
          onClick={() => refetch()}
          disabled={isFetching}
          aria-label="Refresh"
        >
          <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
        </Button>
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
      <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit">
        <button
          onClick={() => setActiveTab("inventory")}
          className={cn(
            "px-4 py-2 rounded-md text-sm font-medium transition-colors",
            activeTab === "inventory"
              ? "bg-background shadow-sm text-foreground"
              : "text-muted-foreground hover:text-foreground"
          )}
        >
          Inventory & Refills
        </button>
        <button
          onClick={() => setActiveTab("dispensing")}
          className={cn(
            "px-4 py-2 rounded-md text-sm font-medium transition-colors",
            activeTab === "dispensing"
              ? "bg-background shadow-sm text-foreground"
              : "text-muted-foreground hover:text-foreground"
          )}
        >
          Prescription Queue
        </button>
      </div>

      {activeTab === "dispensing" ? (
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
