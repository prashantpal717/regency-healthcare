"use client";

/**
 * Billing Dashboard — /billing/dashboard
 * Healthcare-warm command center: today's collections, outstanding, a 7-day
 * trend sparkline, and a payment-method donut. Polls every 30s.
 */

import { useQuery } from "@tanstack/react-query";
import { IndianRupee, TrendingUp, AlertCircle, Receipt, Undo2, Wallet, PieChart } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingPortalApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { BillingHero, StatCard, SectionCard, Sparkline, Donut, BarMeter, type Tone } from "@/components/billing/kit";
import { Skeleton } from "@/components/ui/skeleton";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const METHOD_TONE: Record<string, Tone> = { cash: "emerald", card: "sky", upi: "violet", insurance: "amber" };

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
    <div className="max-w-6xl mx-auto px-4 py-6 space-y-5">
      <BillingHero icon={Wallet} title={d.title} subtitle={d.subtitle} live />
      <BillingNav />

      {isLoading || !data ? (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              icon={IndianRupee}
              label={d.collected}
              value={formatINR(data.collected_paise)}
              tone="emerald"
              emphasis
            >
              <Sparkline values={data.trend.map((p) => p.net_paise)} tone="emerald" />
            </StatCard>
            <StatCard icon={TrendingUp} label={d.net} value={formatINR(data.net_paise)} tone="teal"
              sub={`${data.transaction_count} ${d.transactions.toLowerCase()}`} />
            <StatCard icon={AlertCircle} label={d.outstanding} value={formatINR(data.outstanding_paise)} tone="rose"
              sub={`${data.open_accounts} ${d.openAccounts.toLowerCase()}`} />
            <StatCard icon={Undo2} label={d.refunded} value={formatINR(data.refunded_paise)} tone="amber" />
          </div>

          <div className="grid gap-4 lg:grid-cols-5">
            {/* Payment mix donut */}
            <SectionCard title={d.byMethod} icon={PieChart} className="lg:col-span-2">
              <PaymentMix byMethod={data.by_method} methodLabel={methodLabel} total={data.collected_paise} collectedLabel={d.collected} />
            </SectionCard>

            {/* Method breakdown bars */}
            <SectionCard title={d.transactions} icon={Receipt} className="lg:col-span-3">
              <div className="space-y-3.5">
                {(() => {
                  const entries = (Object.entries(data.by_method) as [string, number][]).filter(([, v]) => v > 0);
                  const maxVal = Math.max(...entries.map(([, v]) => v), 1);
                  return entries.length === 0 ? (
                    <p className="text-sm text-muted-foreground py-6 text-center">—</p>
                  ) : (
                    entries
                      .sort((a, b) => b[1] - a[1])
                      .map(([method, paise]) => (
                        <div key={method}>
                          <BarMeter
                            value={paise}
                            max={maxVal}
                            tone={METHOD_TONE[method] ?? "slate"}
                            label={methodLabel[method] ?? method}
                            right={formatINR(paise)}
                          />
                        </div>
                      ))
                  );
                })()}
              </div>
            </SectionCard>
          </div>
        </>
      )}
    </div>
  );
}

function PaymentMix({
  byMethod, methodLabel, total, collectedLabel,
}: {
  byMethod: Record<string, number>; methodLabel: Record<string, string>; total: number; collectedLabel: string;
}) {
  const segments = (Object.entries(byMethod) as [string, number][])
    .filter(([, v]) => v > 0)
    .map(([method, v]) => ({ value: v, tone: (METHOD_TONE[method] ?? "slate") as Tone, method }));

  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-center sm:gap-6">
      <Donut
        segments={segments}
        center={
          <>
            <span className="text-[10px] uppercase tracking-wider text-muted-foreground">{collectedLabel}</span>
            <span className="text-sm font-bold tabular-nums">{formatINR(total)}</span>
          </>
        }
      />
      <ul className="flex-1 space-y-1.5 w-full">
        {segments.length === 0 ? (
          <li className="text-sm text-muted-foreground text-center">—</li>
        ) : segments.map((s) => (
          <li key={s.method} className="flex items-center justify-between gap-2 text-sm">
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: { emerald: "#059669", sky: "#0284c7", violet: "#7c3aed", amber: "#d97706", slate: "#475569", teal: "#0d9488", rose: "#e11d48" }[s.tone] }} />
              {methodLabel[s.method] ?? s.method}
            </span>
            <span className="font-medium tabular-nums">{formatINR(s.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
