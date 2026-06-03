"use client";

/**
 * Bills & Accounts — /billing/accounts (Epic E4)
 * Searchable list of billing accounts → open one to collect / bill.
 */

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Search, ChevronRight, User } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { billingPortalApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const STATUSES = ["all", "open", "finalised", "closed"] as const;

export default function BillingAccountsPage() {
  return (
    <AdminGuard allow={[...BILLING_ROLES]} portal="billing">
      <Inner />
    </AdminGuard>
  );
}

function Inner() {
  const { t } = useI18n();
  const a = t.billingPortal.accounts;
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<(typeof STATUSES)[number]>("all");

  const { data, isLoading } = useQuery({
    queryKey: ["billing-portal", "accounts", statusFilter],
    queryFn: () =>
      billingPortalApi.listAccounts({
        status: statusFilter === "all" ? undefined : statusFilter,
      }),
  });

  const statusLabel: Record<string, string> = {
    all: a.statusAll, open: a.statusOpen, finalised: a.statusFinalised, closed: a.statusClosed,
  };

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data ?? []).filter((r) => !q || (r.patient_name ?? "").toLowerCase().includes(q));
  }, [data, search]);

  return (
    <div className="max-w-4xl mx-auto px-4 py-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{a.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{a.subtitle}</p>
      </div>
      <BillingNav />

      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
          <Input className="pl-9" placeholder={a.search} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <div className="inline-flex rounded-lg border bg-muted/40 p-1">
          {STATUSES.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setStatusFilter(s)}
              className={
                "px-3 py-1 rounded-md text-sm font-medium transition-colors " +
                (statusFilter === s ? "bg-background shadow-sm text-foreground" : "text-muted-foreground hover:text-foreground")
              }
              aria-pressed={statusFilter === s}
            >
              {statusLabel[s]}
            </button>
          ))}
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}</div>
      ) : rows.length === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{a.empty}</CardContent></Card>
      ) : (
        <div className="space-y-2">
          {rows.map((r) => (
            <Link key={r.account_id} href={`/billing/accounts/${r.account_id}`}>
              <Card className="hover:border-primary/30 hover:shadow-sm transition-all cursor-pointer">
                <CardContent className="p-3 flex items-center gap-3">
                  <span className="h-9 w-9 rounded-full bg-muted flex items-center justify-center shrink-0">
                    <User className="h-4 w-4 text-muted-foreground" aria-hidden />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold truncate">{r.patient_name ?? "—"}</p>
                    <p className="text-xs text-muted-foreground font-mono">{r.account_number}</p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-xs text-muted-foreground">{a.balance}</p>
                    <p className={"font-bold tabular-nums " + (r.balance_paise > 0 ? "text-red-600" : "text-emerald-600")}>
                      {formatINR(r.balance_paise)}
                    </p>
                  </div>
                  <Badge variant={r.status === "open" ? "secondary" : "outline"} className="shrink-0 capitalize">
                    {r.status}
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
