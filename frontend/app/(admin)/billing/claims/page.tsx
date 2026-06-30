"use client";

/**
 * Insurance Claims queue — /billing/claims
 * Healthcare-warm work queue of cashless claims, filterable by status.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ShieldCheck, ChevronRight, FileText } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingClaimsApi, type InsuranceClaim } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { claimTone } from "@/lib/billing/claimStatus";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { BillingHero, SectionCard, StatusPill } from "@/components/billing/kit";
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
    <div className="max-w-4xl mx-auto px-4 py-6 space-y-5">
      <BillingHero icon={ShieldCheck} title={cl.title} subtitle={cl.subtitle} />
      <BillingNav />

      <div className="flex flex-wrap gap-1.5 rounded-2xl border border-border bg-card p-1.5 shadow-sm">
        {STATUSES.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => setStatusFilter(s)}
            className={
              "px-3 py-1.5 rounded-xl text-sm font-medium transition-all " +
              (statusFilter === s ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "text-muted-foreground hover:text-foreground hover:bg-emerald-500/10")
            }
            aria-pressed={statusFilter === s}
          >
            {statusLabel(s)}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="space-y-2.5">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[68px] rounded-2xl" />)}</div>
      ) : (data?.length ?? 0) === 0 ? (
        <SectionCard><p className="py-10 text-center text-sm text-muted-foreground">{cl.empty}</p></SectionCard>
      ) : (
        <div className="space-y-2.5">
          {(data ?? []).map((c: InsuranceClaim) => (
            <Link key={c.id} href={`/billing/claims/${c.id}`} className="block">
              <div className="group flex items-center gap-3 rounded-2xl border border-border bg-card p-3 pr-4 shadow-sm transition-all hover:-translate-y-0.5 hover:border-emerald-200 hover:shadow-md">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-teal-100 to-emerald-100 text-teal-700 dark:from-teal-900/40 dark:to-emerald-900/40 dark:text-teal-300">
                  <ShieldCheck className="h-5 w-5" aria-hidden />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold truncate">{c.patient_name ?? "—"}</p>
                  <p className="flex items-center gap-1.5 text-xs text-muted-foreground truncate">
                    <FileText className="h-3 w-3 shrink-0" aria-hidden />
                    <span className="font-mono">{c.claim_number}</span> · {c.payer_name}
                  </p>
                </div>
                <StatusPill tone={claimTone(c.status)}>{(cl.status as Record<string, string>)[c.status] ?? c.status}</StatusPill>
                <div className="w-24 text-right shrink-0">
                  <p className="text-[11px] text-muted-foreground">{cl.fields.claimed}</p>
                  <p className="font-bold tabular-nums">{formatINR(c.claimed_paise)}</p>
                </div>
                <ChevronRight className="h-5 w-5 text-muted-foreground/60 shrink-0 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
