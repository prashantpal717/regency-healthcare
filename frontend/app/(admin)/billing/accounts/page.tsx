"use client";

/**
 * Bills & Accounts — /billing/accounts
 * Healthcare-warm searchable list of billing accounts → open one to bill.
 */

import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Search, ChevronRight, BedDouble, Loader2, Receipt } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { billingPortalApi, ApiError, type PatientPick } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { BillingHero, SectionCard, StatusPill, type Tone } from "@/components/billing/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const STATUSES = ["all", "open", "finalised", "closed"] as const;
const STATUS_TONE: Record<string, Tone> = { open: "teal", finalised: "amber", closed: "slate", cancelled: "rose" };

function initials(name: string | null): string {
  if (!name) return "—";
  return name.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("");
}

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
  const ipd = t.billingPortal.ipd;
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<(typeof STATUSES)[number]>("all");
  const [ipdOpen, setIpdOpen] = useState(false);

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
    <div className="max-w-4xl mx-auto px-4 py-6 space-y-5">
      <BillingHero
        icon={Receipt}
        title={a.title}
        subtitle={a.subtitle}
        actions={
          <Button size="sm" className="bg-gradient-to-br from-emerald-500 to-teal-600 hover:from-emerald-600 hover:to-teal-700 shadow-sm shadow-emerald-500/20" onClick={() => setIpdOpen(true)}>
            <BedDouble className="h-4 w-4 mr-1.5" aria-hidden />{ipd.newAdmission}
          </Button>
        }
      />
      <BillingNav />

      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
          <Input className="pl-9 rounded-xl h-11" placeholder={a.search} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <div className="inline-flex rounded-xl border border-border bg-card p-1 shadow-sm">
          {STATUSES.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setStatusFilter(s)}
              className={
                "px-3.5 py-1.5 rounded-lg text-sm font-medium transition-all " +
                (statusFilter === s ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "text-muted-foreground hover:text-foreground")
              }
              aria-pressed={statusFilter === s}
            >
              {statusLabel[s]}
            </button>
          ))}
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2.5">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[68px] rounded-2xl" />)}</div>
      ) : rows.length === 0 ? (
        <SectionCard><p className="py-10 text-center text-sm text-muted-foreground">{a.empty}</p></SectionCard>
      ) : (
        <div className="space-y-2.5">
          {rows.map((r) => {
            const credit = r.balance_paise < 0;
            return (
              <Link key={r.account_id} href={`/billing/accounts/${r.account_id}`} className="block">
                <div className="group flex items-center gap-3 rounded-2xl border border-border bg-card p-3 pr-4 shadow-sm transition-all hover:-translate-y-0.5 hover:border-emerald-200 hover:shadow-md">
                  <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-emerald-100 to-teal-100 text-sm font-bold text-emerald-700 dark:from-emerald-900/40 dark:to-teal-900/40 dark:text-emerald-300">
                    {initials(r.patient_name)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <p className="font-semibold truncate">{r.patient_name ?? "—"}</p>
                      {r.account_type === "ipd" && <StatusPill tone="violet">IPD</StatusPill>}
                    </div>
                    <p className="text-xs text-muted-foreground font-mono">{r.account_number}</p>
                  </div>
                  <StatusPill tone={STATUS_TONE[r.status] ?? "slate"}><span className="capitalize">{r.status}</span></StatusPill>
                  <div className="w-24 text-right shrink-0">
                    <p className="text-[11px] text-muted-foreground">{credit ? "Credit" : a.balance}</p>
                    <p className={"font-bold tabular-nums " + (r.balance_paise > 0 ? "text-rose-600" : "text-emerald-600")}>
                      {formatINR(Math.abs(r.balance_paise))}
                    </p>
                  </div>
                  <ChevronRight className="h-5 w-5 text-muted-foreground/60 shrink-0 transition-transform group-hover:translate-x-0.5" aria-hidden />
                </div>
              </Link>
            );
          })}
        </div>
      )}

      {ipdOpen && <OpenIpdDialog onClose={() => setIpdOpen(false)} />}
    </div>
  );
}

function OpenIpdDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const ipd = t.billingPortal.ipd;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const router = useRouter();
  const [q, setQ] = useState("");

  const { data: results } = useQuery({
    queryKey: ["billing-portal", "patient-search", q],
    queryFn: () => billingPortalApi.searchPatients(q),
    enabled: q.trim().length >= 2,
  });

  const open = useMutation({
    mutationFn: (patientId: string) => billingPortalApi.openIpd({ patient_id: patientId }),
    onSuccess: (detail) => { onClose(); router.push(`/billing/accounts/${detail.account_id}`); },
    onError: (e) => {
      const err = e as ApiError;
      let msg = cm.error;
      try { const b = JSON.parse(err?.message ?? ""); if (b?.detail) msg = b.detail; } catch { /* */ }
      toast({ title: msg, variant: "destructive" });
    },
  });

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{ipd.openTitle}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="relative">
            <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
            <Input className="pl-9" placeholder={ipd.searchPatient} value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
          </div>
          <div className="max-h-64 overflow-y-auto space-y-1">
            {q.trim().length >= 2 && (results?.length ?? 0) === 0 ? (
              <p className="text-sm text-muted-foreground text-center py-3">{ipd.noResults}</p>
            ) : (
              (results ?? []).map((p: PatientPick) => (
                <button
                  key={p.id}
                  type="button"
                  disabled={open.isPending}
                  onClick={() => open.mutate(p.id)}
                  className="w-full flex items-center justify-between gap-2 rounded-lg border p-2.5 text-left hover:bg-muted transition-colors disabled:opacity-50"
                >
                  <span>
                    <span className="font-medium block">{p.name}</span>
                    {p.phone && <span className="text-xs text-muted-foreground">{p.phone}</span>}
                  </span>
                  {open.isPending && open.variables === p.id
                    ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                    : <BedDouble className="h-4 w-4 text-violet-600" aria-hidden />}
                </button>
              ))
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
