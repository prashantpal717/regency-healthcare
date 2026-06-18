"use client";

/**
 * Loans (HR/finance) — /hr/loans (HR programme Phase 2).
 *
 * Gated to hr_manager / payroll_admin / finance / admin. Lists loan requests by
 * status; selecting one shows the review panel: approve (set flat rate &
 * tenure → EMI), reject, disburse (generates the schedule), and mark each EMI
 * paid (reducing the outstanding balance until the loan closes).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Landmark, Check, X, Banknote, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { loanApi, ApiError } from "@/lib/api";
import type { LoanInfo } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const STATUSES = ["requested", "approved", "active", "closed", "rejected"] as const;

function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.loans.status as Record<string, string>)[status] ?? status;
  const variant = status === "active" || status === "approved" ? "default"
    : status === "rejected" || status === "cancelled" ? "destructive" : "secondary";
  return <Badge variant={variant}>{label}</Badge>;
}

function LoansInner() {
  const { t } = useI18n();
  const c = t.loans;
  const [filter, setFilter] = useState<string>("requested");
  const [loanId, setLoanId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  const loans = useQuery({
    queryKey: ["hr", "loans", filter],
    queryFn: () => loanApi.listLoans(filter || undefined),
  });

  return (
    <div className="max-w-5xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {c.back}
      </Link>
      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
        <h1 className="text-2xl font-bold tracking-tight">{c.hrTitle}</h1>
        <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.hrSubtitle}</p>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      <div className="flex flex-wrap gap-1 mb-4">
        {STATUSES.map((s) => (
          <button key={s} onClick={() => { setFilter(s); setLoanId(null); }}
            className={cn("px-3 py-1.5 text-sm rounded-md border transition-colors",
              filter === s ? "border-primary bg-accent/50 text-primary" : "text-muted-foreground hover:bg-accent/40")}>
            {(c.status as Record<string, string>)[s]}
          </button>
        ))}
      </div>

      <div className="grid gap-5 md:grid-cols-[300px_1fr]">
        <div>
          {loans.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
            : !loans.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noLoans}</p>
            : (
              <div className="space-y-2">
                {loans.data.map((loan) => (
                  <button key={loan.id} onClick={() => setLoanId(loan.id)}
                    className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                      loanId === loan.id && "border-primary bg-accent/50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-sm truncate">{loan.employee_name}</span>
                      <span className="text-sm font-semibold shrink-0">{formatINR(loan.principal_paise, 2)}</span>
                    </div>
                    <p className="text-xs text-muted-foreground">{(c.types as Record<string, string>)[loan.loan_type] ?? loan.loan_type} · {loan.tenure_months}m</p>
                  </button>
                ))}
              </div>
            )}
        </div>

        <div>
          {loanId ? <ReviewPanel loanId={loanId} onChanged={() => loans.refetch()} onError={onErr} />
            : (
              <Card><CardContent className="flex flex-col items-center gap-2 py-16 text-muted-foreground">
                <Landmark className="h-8 w-8" aria-hidden /><p className="text-sm">{c.selectLoan}</p>
              </CardContent></Card>
            )}
        </div>
      </div>
    </div>
  );
}

function ReviewPanel({ loanId, onChanged, onError }: { loanId: string; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.loans;
  const qc = useQueryClient();
  const [rate, setRate] = useState("");
  const [tenure, setTenure] = useState("");
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);

  const loan = useQuery({ queryKey: ["hr", "loan", loanId], queryFn: () => loanApi.getLoan(loanId) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["hr", "loan", loanId] }); onChanged(); };

  const approve = useMutation({
    mutationFn: () => loanApi.approve(loanId, {
      interest_rate: rate ? parseFloat(rate) : null,
      tenure_months: tenure ? parseInt(tenure, 10) : null, note: note || null,
    }),
    onError, onSuccess: refresh,
  });
  const reject = useMutation({ mutationFn: () => loanApi.reject(loanId, note || null), onError, onSuccess: () => { setRejecting(false); refresh(); } });
  const disburse = useMutation({ mutationFn: () => loanApi.disburse(loanId), onError, onSuccess: refresh });
  const pay = useMutation({ mutationFn: (rid: string) => loanApi.payInstallment(rid), onError, onSuccess: refresh });

  if (loan.isLoading || !loan.data) return <Skeleton className="h-72 w-full rounded-xl" />;
  const l: LoanInfo = loan.data;

  return (
    <Card><CardContent className="p-5 space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-lg font-bold">{l.employee_name}</h2>
          <p className="text-sm text-muted-foreground">
            {(c.types as Record<string, string>)[l.loan_type] ?? l.loan_type}
            {l.reason ? ` · ${l.reason}` : ""}
          </p>
        </div>
        <StatusBadge status={l.status} />
      </div>

      {/* Figures */}
      <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
        <span className="text-muted-foreground">{c.principalLabel}</span><span className="text-right font-medium">{formatINR(l.principal_paise, 2)}</span>
        <span className="text-muted-foreground">{c.interest}</span><span className="text-right">{l.interest_rate}%</span>
        <span className="text-muted-foreground">{c.tenure}</span><span className="text-right">{l.tenure_months}</span>
        {l.emi_paise > 0 && (<><span className="text-muted-foreground">{c.emi}</span><span className="text-right font-medium">{formatINR(l.emi_paise, 2)}</span></>)}
        {l.total_payable_paise > 0 && (<><span className="text-muted-foreground">{c.totalPayable}</span><span className="text-right">{formatINR(l.total_payable_paise, 2)}</span></>)}
        {l.status === "active" && (<><span className="text-muted-foreground">{c.outstanding}</span><span className="text-right font-semibold">{formatINR(l.outstanding_paise, 2)}</span></>)}
      </div>

      {l.review_note && <p className="text-sm text-muted-foreground">{c.reviewNote}: {l.review_note}</p>}

      {/* Actions by state */}
      {l.status === "requested" && !rejecting && (
        <div className="border-t pt-3 flex flex-wrap items-end gap-2">
          <div>
            <label className="text-xs text-muted-foreground">{c.setRate}</label>
            <Input className="w-24" type="number" min={0} step="0.1" placeholder="0" value={rate} onChange={(e) => setRate(e.target.value)} />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{c.setTenure}</label>
            <Input className="w-24" type="number" min={1} placeholder={l.tenure_months.toString()} value={tenure} onChange={(e) => setTenure(e.target.value)} />
          </div>
          <Button disabled={approve.isPending} onClick={() => approve.mutate()}>
            {approve.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
            {c.approve}
          </Button>
          <Button variant="outline" onClick={() => setRejecting(true)}><X className="h-4 w-4 mr-1" aria-hidden /> {c.reject}</Button>
        </div>
      )}
      {l.status === "requested" && rejecting && (
        <div className="border-t pt-3 flex flex-wrap items-end gap-2">
          <Input className="flex-1 min-w-40" placeholder={c.rejectReason} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button variant="destructive" disabled={reject.isPending} onClick={() => reject.mutate()}>{c.reject}</Button>
        </div>
      )}
      {l.status === "approved" && (
        <div className="border-t pt-3">
          <Button disabled={disburse.isPending} onClick={() => disburse.mutate()}>
            {disburse.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Banknote className="h-4 w-4 mr-1" aria-hidden />}
            {c.disburse}
          </Button>
        </div>
      )}

      {/* Repayment schedule */}
      {l.repayments.length > 0 && (
        <div className="border-t pt-3 space-y-1.5">
          <p className="text-sm font-semibold">{c.schedule}</p>
          {l.repayments.map((r) => (
            <div key={r.id} className="flex items-center justify-between text-sm border-b py-1.5 last:border-0">
              <span className="text-muted-foreground">{c.installment} {r.installment_no} · {c.due} {r.due_date ?? "—"}</span>
              <span className="flex items-center gap-2">
                <span className="font-medium">{formatINR(r.amount_paise, 2)}</span>
                {r.status === "paid" ? (
                  <Badge className="bg-emerald-100 text-emerald-700 hover:bg-emerald-100">{c.paid}</Badge>
                ) : (
                  <Button size="sm" variant="outline" disabled={pay.isPending} onClick={() => pay.mutate(r.id)}>{c.markPaid}</Button>
                )}
              </span>
            </div>
          ))}
        </div>
      )}
    </CardContent></Card>
  );
}

export default function HRLoansPage() {
  return (
    <AdminGuard allow={["hr_manager", "payroll_admin", "finance", "admin"]} portal="employee">
      <LoansInner />
    </AdminGuard>
  );
}
