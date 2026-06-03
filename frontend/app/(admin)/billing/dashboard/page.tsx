"use client";

/**
 * Billing Dashboard — /billing/dashboard (Epic E4)
 * Today's collections + outstanding, for the billing desk.
 */

import { useQuery } from "@tanstack/react-query";
import { IndianRupee, TrendingUp, AlertCircle, FolderOpen, Receipt, Undo2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingPortalApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;

export default function BillingDashboardPage() {
  return (
    <AdminGuard allow={[...BILLING_ROLES]} portal="billing">
      <Inner />
    </AdminGuard>
  );
}

function Inner() {
  const { t } = useI18n();
  const d = t.billingPortal.dashboard;
  const cm = t.billingPortal.common;

  const { data, isLoading } = useQuery({
    queryKey: ["billing-portal", "dashboard"],
    queryFn: () => billingPortalApi.dashboard(),
    refetchInterval: 30_000,
  });

  const methodLabel: Record<string, string> = {
    cash: cm.methodCash, card: cm.methodCard, upi: cm.methodUpi, insurance: cm.methodInsurance,
  };

  return (
    <div className="max-w-5xl mx-auto px-4 py-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{d.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{d.subtitle}</p>
      </div>
      <BillingNav />

      {isLoading || !data ? (
        <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-24 rounded-lg" />)}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <Kpi icon={IndianRupee} label={d.collected} value={formatINR(data.collected_paise)} tone="emerald" />
            <Kpi icon={TrendingUp} label={d.net} value={formatINR(data.net_paise)} tone="blue" />
            <Kpi icon={AlertCircle} label={d.outstanding} value={formatINR(data.outstanding_paise)} tone="red" />
            <Kpi icon={Undo2} label={d.refunded} value={formatINR(data.refunded_paise)} tone="amber" />
            <Kpi icon={FolderOpen} label={d.openAccounts} value={String(data.open_accounts)} tone="slate" />
            <Kpi icon={Receipt} label={d.transactions} value={String(data.transaction_count)} tone="slate" />
          </div>

          <Card>
            <CardContent className="p-4">
              <h2 className="text-sm font-bold uppercase tracking-wider text-muted-foreground mb-3">
                {d.byMethod}
              </h2>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {(Object.entries(data.by_method) as [string, number][]).map(([method, paise]) => (
                  <div key={method} className="rounded-lg border p-3">
                    <p className="text-xs text-muted-foreground">{methodLabel[method] ?? method}</p>
                    <p className="text-lg font-bold tabular-nums">{formatINR(paise)}</p>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}

const TONES: Record<string, string> = {
  emerald: "bg-emerald-500/10 text-emerald-600",
  blue: "bg-blue-500/10 text-blue-600",
  red: "bg-red-500/10 text-red-600",
  amber: "bg-amber-500/10 text-amber-600",
  slate: "bg-slate-500/10 text-slate-600",
};

function Kpi({
  icon: Icon, label, value, tone,
}: {
  icon: typeof IndianRupee; label: string; value: string; tone: keyof typeof TONES;
}) {
  return (
    <Card>
      <CardContent className="pt-4 pb-4">
        <div className="flex items-center gap-2 mb-2">
          <span className={`h-8 w-8 rounded-full flex items-center justify-center shrink-0 ${TONES[tone]}`}>
            <Icon className="h-4 w-4" aria-hidden />
          </span>
          <p className="text-xs text-muted-foreground font-medium">{label}</p>
        </div>
        <p className="text-xl font-bold tracking-tight tabular-nums">{value}</p>
      </CardContent>
    </Card>
  );
}
