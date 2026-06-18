"use client";

/**
 * ESS — My Loans — /employee/loans (HR programme Phase 2).
 *
 * The signed-in employee requests a salary advance / loan (amount in ₹, stored
 * as paise), tracks approval, and follows the EMI schedule once disbursed.
 * Approval, disbursement and repayment happen on the HR surface (/hr/loans).
 */

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Landmark, Plus, Loader2, X } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { loanApi, ApiError } from "@/lib/api";
import type { LoanInfo } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const LOAN_TYPES = ["salary_advance", "personal", "emergency", "festival", "other"] as const;

function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.loans.status as Record<string, string>)[status] ?? status;
  const variant = status === "active" || status === "approved" ? "default"
    : status === "rejected" || status === "cancelled" ? "destructive"
    : status === "closed" ? "secondary" : "secondary";
  return <Badge variant={variant}>{label}</Badge>;
}

export default function MyLoansPage() {
  const { t } = useI18n();
  const c = t.loans;
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loans = useQuery({ queryKey: ["employee", "loans"], queryFn: () => loanApi.myLoans() });
  const invalidate = () => qc.invalidateQueries({ queryKey: ["employee", "loans"] });
  const cancel = useMutation({
    mutationFn: (id: string) => loanApi.cancelLoan(id),
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
    onSuccess: invalidate,
  });

  return (
    <div className="max-w-2xl">
      <div className="flex items-start justify-between gap-3 mb-5">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight">{c.myTitle}</h1>
          <p className="text-sm text-muted-foreground mt-1">{c.mySubtitle}</p>
        </div>
        <Button size="sm" onClick={() => setShowForm((v) => !v)}>
          <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.newLoan}
        </Button>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      {showForm && <LoanForm onDone={() => { setShowForm(false); invalidate(); }} onError={setError} />}

      {loans.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
        : !loans.data?.length ? (
          <Card><CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <Landmark className="h-8 w-8" aria-hidden /><p className="text-sm">{c.noMine}</p>
          </CardContent></Card>
        ) : (
          <div className="space-y-3">
            {loans.data.map((loan) => (
              <Card key={loan.id}><CardContent className="p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <p className="font-medium text-sm">{(c.types as Record<string, string>)[loan.loan_type] ?? loan.loan_type}</p>
                    <p className="text-xs text-muted-foreground">
                      {c.principalLabel}: {formatINR(loan.principal_paise, 2)} · {loan.tenure_months}m
                      {loan.interest_rate > 0 ? ` · ${loan.interest_rate}%` : ""}
                    </p>
                  </div>
                  <StatusBadge status={loan.status} />
                </div>

                {(loan.status === "approved" || loan.status === "active" || loan.status === "closed") && (
                  <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    <span>{c.emi}: <b className="text-foreground">{formatINR(loan.emi_paise, 2)}</b></span>
                    <span>{c.totalPayable}: {formatINR(loan.total_payable_paise, 2)}</span>
                    {loan.status === "active" && <span>{c.outstanding}: <b className="text-foreground">{formatINR(loan.outstanding_paise, 2)}</b></span>}
                  </div>
                )}

                {loan.repayments.length > 0 && (
                  <ScheduleStrip loan={loan} />
                )}

                {loan.review_note && <p className="text-xs text-muted-foreground">{c.reviewNote}: {loan.review_note}</p>}

                {loan.status === "requested" && (
                  <Button size="sm" variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate(loan.id)}>
                    <X className="h-4 w-4 mr-1" aria-hidden /> {c.cancel}
                  </Button>
                )}
              </CardContent></Card>
            ))}
          </div>
        )}
    </div>
  );
}

function ScheduleStrip({ loan }: { loan: LoanInfo }) {
  const { t } = useI18n();
  const c = t.loans;
  const paid = loan.repayments.filter((r) => r.status === "paid").length;
  return (
    <div>
      <p className="text-[11px] text-muted-foreground mb-1">{c.schedule} — {paid}/{loan.repayments.length} {c.repayStatus.paid.toLowerCase()}</p>
      <div className="flex flex-wrap gap-1">
        {loan.repayments.map((r) => (
          <span key={r.id} title={`${c.installment} ${r.installment_no} · ${formatINR(r.amount_paise, 2)}`}
            className={`h-6 w-6 rounded text-[10px] grid place-items-center ${r.status === "paid" ? "bg-emerald-500 text-white" : "bg-muted text-muted-foreground"}`}>
            {r.installment_no}
          </span>
        ))}
      </div>
    </div>
  );
}

function LoanForm({ onDone, onError }: { onDone: () => void; onError: (e: string) => void }) {
  const { t } = useI18n();
  const c = t.loans;
  const [type, setType] = useState<string>("salary_advance");
  const [amount, setAmount] = useState("");
  const [tenure, setTenure] = useState("6");
  const [reason, setReason] = useState("");

  const create = useMutation({
    mutationFn: () => loanApi.requestLoan({
      loan_type: type, principal_paise: Math.round(parseFloat(amount) * 100),
      tenure_months: parseInt(tenure, 10), reason: reason || null,
    }),
    onError: (e) => onError(e instanceof ApiError ? e.message : String(e)),
    onSuccess: onDone,
  });

  const valid = parseFloat(amount) > 0 && parseInt(tenure, 10) >= 1;

  return (
    <Card className="mb-4"><CardContent className="grid gap-2 p-4 sm:grid-cols-2">
      <select value={type} onChange={(e) => setType(e.target.value)} aria-label={c.loanType}
        className="rounded-md border bg-background px-3 py-2 text-sm sm:col-span-2">
        {LOAN_TYPES.map((lt) => <option key={lt} value={lt}>{(c.types as Record<string, string>)[lt]}</option>)}
      </select>
      <Input type="number" min={0} step="0.01" placeholder={c.principal} value={amount} onChange={(e) => setAmount(e.target.value)} />
      <Input type="number" min={1} max={120} placeholder={c.tenure} value={tenure} onChange={(e) => setTenure(e.target.value)} />
      <Input className="sm:col-span-2" placeholder={c.reason} value={reason} onChange={(e) => setReason(e.target.value)} />
      <Button size="sm" className="sm:col-span-2 w-fit" disabled={!valid || create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? c.requesting : c.request}
      </Button>
    </CardContent></Card>
  );
}
