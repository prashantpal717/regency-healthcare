"use client";

/**
 * Reimbursements (HR/finance) — /hr/reimbursements (HR programme Phase 2).
 *
 * Gated to hr_manager / payroll_admin / finance / admin. Lists submitted claims;
 * selecting one shows its line items and the review actions: approve (in full
 * or at a reduced amount), reject with a reason, or mark paid.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Receipt, Check, X, IndianRupee, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { reimbursementApi, ApiError } from "@/lib/api";
import type { ReimbursementClaimInfo } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const STATUSES = ["submitted", "approved", "paid", "rejected"] as const;

function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.reimbursements.status as Record<string, string>)[status] ?? status;
  const variant = status === "paid" || status === "approved" ? "default"
    : status === "rejected" ? "destructive" : "secondary";
  return <Badge variant={variant}>{label}</Badge>;
}

function ReimbursementsInner() {
  const { t } = useI18n();
  const c = t.reimbursements;
  const [filter, setFilter] = useState<string>("submitted");
  const [claimId, setClaimId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  const claims = useQuery({
    queryKey: ["hr", "reimbursements", filter],
    queryFn: () => reimbursementApi.listClaims(filter || undefined),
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

      <div className="flex gap-1 mb-4">
        {STATUSES.map((s) => (
          <button key={s} onClick={() => { setFilter(s); setClaimId(null); }}
            className={cn("px-3 py-1.5 text-sm rounded-md border transition-colors",
              filter === s ? "border-primary bg-accent/50 text-primary" : "text-muted-foreground hover:bg-accent/40")}>
            {(c.status as Record<string, string>)[s]}
          </button>
        ))}
      </div>

      <div className="grid gap-5 md:grid-cols-[300px_1fr]">
        <div>
          {claims.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
            : !claims.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noClaims}</p>
            : (
              <div className="space-y-2">
                {claims.data.map((claim) => (
                  <button key={claim.id} onClick={() => setClaimId(claim.id)}
                    className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                      claimId === claim.id && "border-primary bg-accent/50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-sm truncate">{claim.employee_name}</span>
                      <span className="text-sm font-semibold shrink-0">{formatINR(claim.total_paise, 2)}</span>
                    </div>
                    <p className="text-xs text-muted-foreground truncate">{claim.title}</p>
                  </button>
                ))}
              </div>
            )}
        </div>

        <div>
          {claimId ? <ReviewPanel claimId={claimId} onChanged={() => { claims.refetch(); }} onError={onErr} />
            : (
              <Card><CardContent className="flex flex-col items-center gap-2 py-16 text-muted-foreground">
                <Receipt className="h-8 w-8" aria-hidden /><p className="text-sm">{c.selectClaim}</p>
              </CardContent></Card>
            )}
        </div>
      </div>
    </div>
  );
}

function ReviewPanel({ claimId, onChanged, onError }: { claimId: string; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.reimbursements;
  const qc = useQueryClient();
  const [approveAmt, setApproveAmt] = useState("");
  const [note, setNote] = useState("");
  const [payRef, setPayRef] = useState("");
  const [rejecting, setRejecting] = useState(false);

  const claim = useQuery({ queryKey: ["hr", "reimbursement", claimId], queryFn: () => reimbursementApi.getClaim(claimId) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["hr", "reimbursement", claimId] }); onChanged(); };

  const approve = useMutation({
    mutationFn: () => reimbursementApi.approve(claimId, {
      approved_paise: approveAmt ? Math.round(parseFloat(approveAmt) * 100) : null, note: note || null,
    }),
    onError, onSuccess: refresh,
  });
  const reject = useMutation({
    mutationFn: () => reimbursementApi.reject(claimId, note || null),
    onError, onSuccess: () => { setRejecting(false); refresh(); },
  });
  const pay = useMutation({
    mutationFn: () => reimbursementApi.pay(claimId, payRef || null),
    onError, onSuccess: refresh,
  });

  if (claim.isLoading || !claim.data) return <Skeleton className="h-72 w-full rounded-xl" />;
  const cl: ReimbursementClaimInfo = claim.data;

  return (
    <Card><CardContent className="p-5 space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-lg font-bold">{cl.title}</h2>
          <p className="text-sm text-muted-foreground">
            {cl.employee_name} · {(c.categories as Record<string, string>)[cl.category] ?? cl.category}
          </p>
        </div>
        <StatusBadge status={cl.status} />
      </div>

      {/* Items */}
      <div className="space-y-1.5">
        <p className="text-sm font-semibold">{c.items}</p>
        {cl.items.map((it) => (
          <div key={it.id} className="flex items-center justify-between text-sm border-b py-1.5 last:border-0">
            <div>
              <p>{it.description}</p>
              <p className="text-xs text-muted-foreground">{it.expense_date ?? ""}{it.receipt_name ? ` · ${it.receipt_name}` : ""}</p>
            </div>
            <span className="font-medium">{formatINR(it.amount_paise, 2)}</span>
          </div>
        ))}
        <div className="flex items-center justify-between pt-1 font-semibold">
          <span>{c.claimed}</span><span>{formatINR(cl.total_paise, 2)}</span>
        </div>
        {cl.approved_paise != null && (
          <div className="flex items-center justify-between text-sm text-emerald-600">
            <span>{c.approved}</span><span>{formatINR(cl.approved_paise, 2)}</span>
          </div>
        )}
      </div>

      {cl.review_note && <p className="text-sm text-muted-foreground">{c.reviewNote}: {cl.review_note}</p>}

      {/* Actions by state */}
      {cl.status === "submitted" && !rejecting && (
        <div className="border-t pt-3 space-y-2">
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label className="text-xs text-muted-foreground">{c.approveAmount}</label>
              <Input className="w-32" type="number" min={0} step="0.01" placeholder={(cl.total_paise / 100).toString()}
                value={approveAmt} onChange={(e) => setApproveAmt(e.target.value)} />
            </div>
            <Button disabled={approve.isPending} onClick={() => approve.mutate()}>
              {approve.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
              {c.approve}
            </Button>
            <Button variant="outline" onClick={() => setRejecting(true)}>
              <X className="h-4 w-4 mr-1" aria-hidden /> {c.reject}
            </Button>
          </div>
        </div>
      )}
      {cl.status === "submitted" && rejecting && (
        <div className="border-t pt-3 flex flex-wrap items-end gap-2">
          <Input className="flex-1 min-w-40" placeholder={c.rejectReason} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button variant="destructive" disabled={reject.isPending} onClick={() => reject.mutate()}>{c.reject}</Button>
        </div>
      )}
      {cl.status === "approved" && (
        <div className="border-t pt-3 flex flex-wrap items-end gap-2">
          <Input className="flex-1 min-w-40" placeholder={c.paymentRef} value={payRef} onChange={(e) => setPayRef(e.target.value)} />
          <Button disabled={pay.isPending} onClick={() => pay.mutate()}>
            {pay.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <IndianRupee className="h-4 w-4 mr-1" aria-hidden />}
            {c.pay}
          </Button>
        </div>
      )}
      {cl.status === "paid" && (
        <p className="border-t pt-3 text-sm text-emerald-600">{c.paid}{cl.payment_ref ? ` · ${cl.payment_ref}` : ""}</p>
      )}
    </CardContent></Card>
  );
}

export default function HRReimbursementsPage() {
  return (
    <AdminGuard allow={["hr_manager", "payroll_admin", "finance", "admin"]} portal="employee">
      <ReimbursementsInner />
    </AdminGuard>
  );
}
