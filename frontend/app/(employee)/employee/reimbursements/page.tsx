"use client";

/**
 * ESS — My Reimbursements — /employee/reimbursements (HR programme Phase 2).
 *
 * The signed-in employee raises expense claims (line items with amounts in ₹,
 * stored as paise), submits drafts for approval, and tracks status through to
 * payment. Review/approval happens on the HR surface (/hr/reimbursements).
 */

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Receipt, Plus, Trash2, Send, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { reimbursementApi, ApiError } from "@/lib/api";
import type { ReimbursementClaimInfo } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const CATEGORIES = ["travel", "medical", "food", "communication", "training", "other"] as const;

function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.reimbursements.status as Record<string, string>)[status] ?? status;
  const variant = status === "paid" || status === "approved" ? "default"
    : status === "rejected" ? "destructive" : "secondary";
  return <Badge variant={variant}>{label}</Badge>;
}

interface DraftItem { description: string; amount: string; expense_date: string; receipt_name: string }

export default function MyReimbursementsPage() {
  const { t } = useI18n();
  const c = t.reimbursements;
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const claims = useQuery({ queryKey: ["employee", "reimbursements"], queryFn: () => reimbursementApi.myClaims() });
  const invalidate = () => qc.invalidateQueries({ queryKey: ["employee", "reimbursements"] });
  const submit = useMutation({
    mutationFn: (id: string) => reimbursementApi.submitClaim(id),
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
          <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.newClaim}
        </Button>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      {showForm && <ClaimForm onDone={() => { setShowForm(false); invalidate(); }} onError={setError} />}

      {claims.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
        : !claims.data?.length ? (
          <Card><CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <Receipt className="h-8 w-8" aria-hidden /><p className="text-sm">{c.noMine}</p>
          </CardContent></Card>
        ) : (
          <div className="space-y-2">
            {claims.data.map((claim) => (
              <Card key={claim.id}><CardContent className="p-4">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-medium text-sm truncate">{claim.title}</p>
                    <p className="text-xs text-muted-foreground">
                      {(c.categories as Record<string, string>)[claim.category] ?? claim.category}
                      {" · "}{claim.items.length} {c.items.toLowerCase()}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="font-semibold text-sm">{formatINR(claim.total_paise, 2)}</p>
                    <StatusBadge status={claim.status} />
                  </div>
                </div>
                {claim.status === "approved" && claim.approved_paise !== claim.total_paise && (
                  <p className="text-xs text-muted-foreground mt-1">{c.approved}: {formatINR(claim.approved_paise, 2)}</p>
                )}
                {claim.review_note && <p className="text-xs text-muted-foreground mt-1">{c.reviewNote}: {claim.review_note}</p>}
                {claim.status === "draft" && (
                  <div className="mt-2">
                    <Button size="sm" variant="outline" disabled={submit.isPending} onClick={() => submit.mutate(claim.id)}>
                      {submit.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Send className="h-4 w-4 mr-1" aria-hidden />}
                      {c.submit}
                    </Button>
                  </div>
                )}
              </CardContent></Card>
            ))}
          </div>
        )}
    </div>
  );
}

function ClaimForm({ onDone, onError }: { onDone: () => void; onError: (e: string) => void }) {
  const { t } = useI18n();
  const c = t.reimbursements;
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<string>("travel");
  const [items, setItems] = useState<DraftItem[]>([{ description: "", amount: "", expense_date: "", receipt_name: "" }]);

  const setItem = (i: number, patch: Partial<DraftItem>) =>
    setItems((arr) => arr.map((it, j) => (j === i ? { ...it, ...patch } : it)));

  const create = useMutation({
    mutationFn: () => reimbursementApi.createClaim({
      title, category,
      items: items.filter((it) => it.description && it.amount).map((it) => ({
        description: it.description,
        amount_paise: Math.round(parseFloat(it.amount) * 100),
        expense_date: it.expense_date || null,
        receipt_name: it.receipt_name || null,
      })),
    }),
    onError: (e) => onError(e instanceof ApiError ? e.message : String(e)),
    onSuccess: onDone,
  });

  const total = items.reduce((s, it) => s + (parseFloat(it.amount) || 0), 0);

  return (
    <Card className="mb-4"><CardContent className="space-y-3 p-4">
      <Input placeholder={c.claimTitle} value={title} onChange={(e) => setTitle(e.target.value)} />
      <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label={c.category}
        className="w-full rounded-md border bg-background px-3 py-2 text-sm">
        {CATEGORIES.map((cat) => <option key={cat} value={cat}>{(c.categories as Record<string, string>)[cat]}</option>)}
      </select>

      <div className="space-y-2">
        {items.map((it, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <Input className="flex-1 min-w-32" placeholder={c.itemDesc} value={it.description} onChange={(e) => setItem(i, { description: e.target.value })} />
            <Input className="w-24" type="number" min={0} step="0.01" placeholder={c.amount} value={it.amount} onChange={(e) => setItem(i, { amount: e.target.value })} />
            <Input className="w-36" type="date" value={it.expense_date} onChange={(e) => setItem(i, { expense_date: e.target.value })} aria-label={c.expenseDate} />
            <Input className="w-32" placeholder={c.receipt} value={it.receipt_name} onChange={(e) => setItem(i, { receipt_name: e.target.value })} />
            {items.length > 1 && (
              <button onClick={() => setItems((arr) => arr.filter((_, j) => j !== i))} aria-label="remove" className="text-muted-foreground hover:text-destructive">
                <Trash2 className="h-4 w-4" aria-hidden />
              </button>
            )}
          </div>
        ))}
        <Button size="sm" variant="ghost" onClick={() => setItems((a) => [...a, { description: "", amount: "", expense_date: "", receipt_name: "" }])}>
          <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.addItem}
        </Button>
      </div>

      <div className="flex items-center justify-between border-t pt-3">
        <span className="text-sm font-medium">{c.claimed}: {formatINR(Math.round(total * 100), 2)}</span>
        <Button size="sm" disabled={!title || total <= 0 || create.isPending} onClick={() => create.mutate()}>
          {create.isPending ? c.creating : c.create}
        </Button>
      </div>
    </CardContent></Card>
  );
}
