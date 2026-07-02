"use client";

/**
 * Day Close — /billing/day-close
 * Healthcare-warm cashier reconciliation: collections by method for a date.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarCheck, IndianRupee, Receipt } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingPortalApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { BillingHero, SectionCard, StatCard, BarMeter, type Tone } from "@/components/billing/kit";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const METHOD_TONE: Record<string, Tone> = { cash: "emerald", card: "sky", upi: "violet", insurance: "amber" };

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function DayClosePage() {
  return (
    <AdminGuard allow={[...BILLING_ROLES]} portal="billing">
      <Inner />
    </AdminGuard>
  );
}

function Inner() {
  const { t } = useI18n();
  const dc = t.billingPortal.dayClose;
  const cm = t.billingPortal.common;
  const [date, setDate] = useState(today());

  const { data, isLoading } = useQuery({
    queryKey: ["billing-portal", "day-close", date],
    queryFn: () => billingPortalApi.dayClose({ date }),
  });

  const methodLabel: Record<string, string> = {
    cash: cm.methodCash, card: cm.methodCard, upi: cm.methodUpi, insurance: cm.methodInsurance,
  };
  const maxLine = Math.max(...(data?.lines ?? []).map((l) => l.amount_paise), 1);

  return (
    <div className="max-w-2xl mx-auto px-4 py-6 space-y-5">
      <BillingHero
        icon={CalendarCheck}
        title={dc.title}
        subtitle={dc.subtitle}
        actions={
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-44 rounded-xl bg-white/80 dark:bg-white/5" />
        }
      />
      <BillingNav />

      {isLoading || !data ? (
        <Skeleton className="h-44 rounded-2xl" />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4">
            <StatCard icon={IndianRupee} label={dc.total} value={formatINR(data.total_paise)} tone="emerald" emphasis />
            <StatCard icon={Receipt} label={dc.count} value={String(data.transaction_count)} tone="teal" />
          </div>

          <SectionCard title={dc.title} icon={CalendarCheck}>
            {data.lines.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">{dc.empty}</p>
            ) : (
              <div className="space-y-4">
                {data.lines.map((l) => (
                  <div key={l.method}>
                    <BarMeter
                      value={l.amount_paise}
                      max={maxLine}
                      tone={METHOD_TONE[l.method] ?? "slate"}
                      label={
                        <span className="capitalize">{methodLabel[l.method] ?? l.method} · <span className="text-muted-foreground">{l.count} {dc.count.toLowerCase()}</span></span>
                      }
                      right={formatINR(l.amount_paise)}
                    />
                  </div>
                ))}
                <div className="flex items-center justify-between border-t pt-3 text-sm font-bold">
                  <span>{dc.total}</span>
                  <span className="tabular-nums">{formatINR(data.total_paise)}</span>
                </div>
              </div>
            )}
          </SectionCard>
        </>
      )}
    </div>
  );
}
