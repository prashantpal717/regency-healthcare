"use client";

/**
 * Day Close — /billing/day-close (Epic E4)
 * Cashier collections grouped by payment method for a chosen date.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingPortalApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;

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

  return (
    <div className="max-w-2xl mx-auto px-4 py-6 space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{dc.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{dc.subtitle}</p>
      </div>
      <BillingNav />

      <div className="flex items-center gap-2">
        <span className="text-sm text-muted-foreground">{dc.date}:</span>
        <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-44" />
      </div>

      {isLoading || !data ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : (
        <Card>
          <CardContent className="p-0">
            <table className="w-full text-sm">
              <thead className="bg-muted text-muted-foreground">
                <tr>
                  <th className="text-left font-medium px-4 py-2.5">{dc.method}</th>
                  <th className="text-right font-medium px-4 py-2.5">{dc.count}</th>
                  <th className="text-right font-medium px-4 py-2.5">{dc.amount}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {data.lines.length === 0 ? (
                  <tr><td colSpan={3} className="px-4 py-8 text-center text-muted-foreground">{dc.empty}</td></tr>
                ) : (
                  data.lines.map((l) => (
                    <tr key={l.method}>
                      <td className="px-4 py-2.5 capitalize font-medium">{methodLabel[l.method] ?? l.method}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums text-muted-foreground">{l.count}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums font-medium">{formatINR(l.amount_paise)}</td>
                    </tr>
                  ))
                )}
              </tbody>
              {data.lines.length > 0 && (
                <tfoot className="border-t-2">
                  <tr className="font-bold">
                    <td className="px-4 py-2.5">{dc.total}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{data.transaction_count}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{formatINR(data.total_paise)}</td>
                  </tr>
                </tfoot>
              )}
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
