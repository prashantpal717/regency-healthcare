"use client";

/**
 * Insurance Claims queue — /billing/claims (Epic E6)
 * Work queue of cashless claims, filterable by status.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ShieldCheck, ChevronRight } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingClaimsApi, type InsuranceClaim } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { statusTone } from "@/lib/billing/claimStatus";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const STATUSES = ["all", "eligibility", "preauth", "submitted", "queried", "approved", "settled", "denied"] as const;

export default function ClaimsQueuePage() {
  return (
    <AdminGuard allow={[...BILLING_ROLES]} portal="billing">
      <Inner />
    </AdminGuard>
  );
}

function Inner() {
  const { t } = useI18n();
  const cl = t.billingPortal.claims;
  const [statusFilter, setStatusFilter] = useState<(typeof STATUSES)[number]>("all");

  const { data, isLoading } = useQuery({
    queryKey: ["billing-claims", statusFilter],
    queryFn: () => billingClaimsApi.list({ status: statusFilter === "all" ? undefined : statusFilter }),
  });

  const statusLabel = (s: string) =>
    s === "all" ? cl.statusAll : (cl.status as Record<string, string>)[s] ?? s;

  return (
    <div className="max-w-4xl mx-auto px-4 py-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{cl.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{cl.subtitle}</p>
      </div>
      <BillingNav />

      <div className="flex flex-wrap gap-1">
        {STATUSES.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => setStatusFilter(s)}
            className={
              "px-3 py-1 rounded-md text-sm font-medium transition-colors " +
              (statusFilter === s ? "bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground hover:bg-muted")
            }
            aria-pressed={statusFilter === s}
          >
            {statusLabel(s)}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}</div>
      ) : (data?.length ?? 0) === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{cl.empty}</CardContent></Card>
      ) : (
        <div className="space-y-2">
          {(data ?? []).map((c: InsuranceClaim) => (
            <Link key={c.id} href={`/billing/claims/${c.id}`}>
              <Card className="hover:border-primary/30 hover:shadow-sm transition-all cursor-pointer">
                <CardContent className="p-3 flex items-center gap-3">
                  <span className="h-9 w-9 rounded-full bg-muted flex items-center justify-center shrink-0">
                    <ShieldCheck className="h-4 w-4 text-muted-foreground" aria-hidden />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold truncate">{c.patient_name ?? "—"}</p>
                    <p className="text-xs text-muted-foreground truncate">
                      <span className="font-mono">{c.claim_number}</span> · {c.payer_name}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-xs text-muted-foreground">{cl.fields.claimed}</p>
                    <p className="font-bold tabular-nums">{formatINR(c.claimed_paise)}</p>
                  </div>
                  <Badge variant={statusTone(c.status)} className="shrink-0">
                    {(cl.status as Record<string, string>)[c.status] ?? c.status}
                  </Badge>
                  <ChevronRight className="h-5 w-5 text-muted-foreground shrink-0" aria-hidden />
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
