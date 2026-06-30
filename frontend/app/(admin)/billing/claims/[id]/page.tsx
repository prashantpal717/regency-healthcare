"use client";

/**
 * Claim detail — /billing/claims/[id] (Epic E6)
 * Status stepper, amounts, event history, and lifecycle transition actions.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowLeft, Loader2, Check, ShieldCheck } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { billingClaimsApi, ApiError, type ClaimTransitionInput } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { SectionCard, StatusPill, BarMeter } from "@/components/billing/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { claimTone } from "@/lib/billing/claimStatus";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const STEPS = ["eligibility", "preauth", "submitted", "approved", "settled"] as const;
type Action = "preauth" | "submit" | "query" | "approve" | "settle" | "deny";

function toPaise(r: string | number): number { return Math.round(Number(r) * 100); }
function apiError(err: unknown, fallback: string): string {
  const e = err as ApiError;
  try { const b = JSON.parse(e?.message ?? ""); if (b?.detail) return String(b.detail); } catch { /* */ }
  return fallback;
}

export default function ClaimDetailPage() {
  return (
    <AdminGuard allow={[...BILLING_ROLES]} portal="billing">
      <Inner />
    </AdminGuard>
  );
}

function Inner() {
  const { t } = useI18n();
  const cl = t.billingPortal.claims;
  const { id } = useParams<{ id: string }>();
  const [action, setAction] = useState<Action | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["billing-claims", "detail", id],
    queryFn: () => billingClaimsApi.get(id),
    enabled: !!id,
  });

  if (isLoading || !data) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-6 space-y-4">
        <BillingNav />
        <Skeleton className="h-24 rounded-2xl" />
        <Skeleton className="h-40 rounded-2xl" />
      </div>
    );
  }

  const statusLabel = (cl.status as Record<string, string>)[data.status] ?? data.status;
  const stepIdx = STEPS.indexOf(data.status as (typeof STEPS)[number]);
  const terminal = data.status === "settled" || data.status === "denied";
  const denied = data.status === "denied";

  // Which actions are offered for the current status.
  const offered: Action[] = [];
  if (!terminal) {
    if (data.status === "eligibility") offered.push("preauth");
    else if (data.status === "preauth") offered.push("submit");
    else if (data.status === "submitted" || data.status === "queried") offered.push("approve", "query");
    else if (data.status === "approved") offered.push("settle");
    offered.push("deny");
  }
  const actionLabel: Record<Action, string> = {
    preauth: cl.actions.preauth, submit: cl.actions.submit, query: cl.actions.query,
    approve: cl.actions.approve, settle: cl.actions.settle, deny: cl.actions.deny,
  };

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 space-y-5">
      <BillingNav />
      <Link href="/billing/claims" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {cl.back}
      </Link>

      {/* Header */}
      <div className="rounded-2xl border border-border bg-card p-4 shadow-sm">
        <div className="flex items-start gap-3">
          <span className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-teal-100 to-emerald-100 text-teal-700 dark:from-teal-900/40 dark:to-emerald-900/40 dark:text-teal-300">
            <ShieldCheck className="h-6 w-6" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-lg font-bold truncate">{data.patient_name ?? "—"}</p>
              <StatusPill tone={claimTone(data.status)}>{statusLabel}</StatusPill>
            </div>
            <p className="text-xs text-muted-foreground font-mono">{data.claim_number}</p>
            <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>{cl.fields.payer}: <span className="font-medium text-foreground/80">{data.payer_name}</span></span>
              {data.policy_no && <span>{cl.fields.policy}: {data.policy_no}</span>}
              {data.member_id && <span>{cl.fields.member}: {data.member_id}</span>}
              {data.preauth_no && <span>{cl.fields.preauthNo}: {data.preauth_no}</span>}
            </div>
          </div>
        </div>
      </div>

      {/* Stepper */}
      <div className="rounded-2xl border border-border bg-card px-4 py-4 shadow-sm">
        <div className="flex items-center">
          {STEPS.map((s, i) => {
            const done = stepIdx >= i && !denied;
            const isCurrent = stepIdx === i && !denied;
            return (
              <div key={s} className="flex flex-1 items-center last:flex-none">
                <div className="flex flex-col items-center gap-1.5">
                  <span className={
                    "grid h-8 w-8 place-items-center rounded-full text-xs font-semibold transition-colors " +
                    (done
                      ? "bg-gradient-to-br from-emerald-500 to-teal-600 text-white shadow-sm shadow-emerald-500/30"
                      : isCurrent ? "bg-emerald-500/15 text-emerald-700 ring-2 ring-emerald-500/40"
                      : "bg-muted text-muted-foreground")
                  }>
                    {done ? <Check className="h-4 w-4" aria-hidden /> : i + 1}
                  </span>
                  <span className={"text-[10px] text-center " + (done || isCurrent ? "font-medium text-foreground" : "text-muted-foreground")}>
                    {(cl.status as Record<string, string>)[s]}
                  </span>
                </div>
                {i < STEPS.length - 1 && (
                  <div className={"mx-1 mb-5 h-0.5 flex-1 rounded-full " + (stepIdx > i && !denied ? "bg-gradient-to-r from-emerald-500 to-teal-500" : "bg-muted")} />
                )}
              </div>
            );
          })}
        </div>
        {denied && <p className="mt-3 text-center text-xs font-medium text-rose-600">{cl.status.denied}</p>}
      </div>

      {/* Amounts + settlement progress */}
      <SectionCard title={cl.amounts}>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <AmtCard label={cl.fields.claimed} value={formatINR(data.claimed_paise)} />
          <AmtCard label={cl.fields.approved} value={formatINR(data.approved_paise)} tone="teal" />
          <AmtCard label={cl.fields.disallowed} value={formatINR(data.disallowed_paise)} tone="rose" />
          <AmtCard label={cl.fields.copay} value={formatINR(data.copay_paise)} tone="amber" />
          <AmtCard label={cl.fields.settled} value={formatINR(data.settled_paise)} tone="emerald" strong />
        </div>
        {data.claimed_paise > 0 && (
          <div className="mt-4">
            <BarMeter value={data.settled_paise} max={data.claimed_paise} tone="emerald"
              label={`${cl.fields.settled} / ${cl.fields.claimed}`}
              right={`${formatINR(data.settled_paise)} · ${formatINR(data.claimed_paise)}`} />
          </div>
        )}
      </SectionCard>

      {/* Actions */}
      {offered.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {offered.map((a) => (
            <Button key={a} size="sm"
              variant={a === "deny" ? "outline" : "default"}
              className={a === "deny" ? "text-rose-600 border-rose-200 hover:bg-rose-50" : "bg-gradient-to-br from-emerald-500 to-teal-600 hover:from-emerald-600 hover:to-teal-700 shadow-sm shadow-emerald-500/20"}
              onClick={() => setAction(a)}>
              {actionLabel[a]}
            </Button>
          ))}
        </div>
      )}

      {/* History timeline */}
      <SectionCard title={cl.history}>
        <ol className="relative space-y-3 pl-1">
          {(data.events ?? []).map((e, i, arr) => (
            <li key={e.id} className="relative flex gap-3 pl-4">
              <span className="absolute left-0 top-1.5 h-2 w-2 -translate-x-1/2 rounded-full" style={{ backgroundColor: { emerald: "#059669", teal: "#0d9488", sky: "#0284c7", amber: "#d97706", rose: "#e11d48", violet: "#7c3aed", slate: "#94a3b8" }[claimTone(e.status)] }} />
              {i < arr.length - 1 && <span className="absolute left-0 top-3 h-full w-px -translate-x-1/2 bg-border" aria-hidden />}
              <div className="min-w-0 flex-1 pb-1">
                <div className="flex items-center gap-2">
                  <StatusPill tone={claimTone(e.status)}>{(cl.status as Record<string, string>)[e.status] ?? e.status}</StatusPill>
                  <span className="text-xs text-muted-foreground">{new Date(e.at).toLocaleString("en-IN")}</span>
                </div>
                {e.note && <p className="mt-0.5 text-sm">{e.note}</p>}
              </div>
            </li>
          ))}
        </ol>
      </SectionCard>

      {action && (
        <ActionDialog id={id} action={action} defaultApproved={data.approved_paise} onClose={() => setAction(null)} />
      )}
    </div>
  );
}

function AmtCard({ label, value, tone, strong }: { label: string; value: string; tone?: "teal" | "rose" | "amber" | "emerald"; strong?: boolean }) {
  const text = tone === "emerald" ? "text-emerald-600" : tone === "teal" ? "text-teal-600" : tone === "rose" ? "text-rose-600" : tone === "amber" ? "text-amber-600" : "";
  return (
    <div className="rounded-xl border border-border/70 bg-muted/30 p-2.5">
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <p className={"tabular-nums mt-0.5 " + (strong ? "text-base font-bold " : "font-semibold ") + text}>{value}</p>
    </div>
  );
}

function ActionDialog({ id, action, defaultApproved, onClose }: { id: string; action: Action; defaultApproved: number; onClose: () => void }) {
  const { t } = useI18n();
  const cl = t.billingPortal.claims;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [f, setF] = useState({
    note: "", preauthNo: "", claimNo: "",
    approved: defaultApproved ? (defaultApproved / 100).toFixed(2) : "",
    disallowed: "", copay: "", settled: defaultApproved ? (defaultApproved / 100).toFixed(2) : "",
  });

  const m = useMutation({
    mutationFn: () => {
      const body: ClaimTransitionInput = { action };
      if (f.note) body.note = f.note;
      if (action === "preauth") { body.preauth_no = f.preauthNo || undefined; if (f.approved) body.approved_paise = toPaise(f.approved); }
      if (action === "submit") body.payer_claim_no = f.claimNo || undefined;
      if (action === "approve") {
        body.approved_paise = toPaise(f.approved);
        if (f.disallowed) body.disallowed_paise = toPaise(f.disallowed);
        if (f.copay) body.copay_paise = toPaise(f.copay);
      }
      if (action === "settle") body.settled_paise = toPaise(f.settled);
      return billingClaimsApi.transition(id, body);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["billing-claims", "detail", id] });
      qc.invalidateQueries({ queryKey: ["billing-claims"] });
      onClose();
    },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  const labelMap: Record<Action, string> = {
    preauth: cl.actions.preauth, submit: cl.actions.submit, query: cl.actions.query,
    approve: cl.actions.approve, settle: cl.actions.settle, deny: cl.actions.deny,
  };
  const valid =
    action === "approve" ? Number(f.approved) >= 0 && f.approved !== "" :
    action === "settle" ? Number(f.settled) > 0 :
    true;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{labelMap[action]}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          {action === "preauth" && (<>
            <Field label={cl.fields.preauthNo}><Input value={f.preauthNo} onChange={(e) => setF({ ...f, preauthNo: e.target.value })} autoFocus /></Field>
            <Field label={cl.fields.approved}><Input type="number" min={0} step="0.01" value={f.approved} onChange={(e) => setF({ ...f, approved: e.target.value })} /></Field>
          </>)}
          {action === "submit" && (
            <Field label={cl.fields.claimNo}><Input value={f.claimNo} onChange={(e) => setF({ ...f, claimNo: e.target.value })} autoFocus /></Field>
          )}
          {action === "approve" && (<>
            <Field label={cl.fields.approved}><Input type="number" min={0} step="0.01" value={f.approved} onChange={(e) => setF({ ...f, approved: e.target.value })} autoFocus /></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={cl.fields.disallowed}><Input type="number" min={0} step="0.01" value={f.disallowed} onChange={(e) => setF({ ...f, disallowed: e.target.value })} /></Field>
              <Field label={cl.fields.copay}><Input type="number" min={0} step="0.01" value={f.copay} onChange={(e) => setF({ ...f, copay: e.target.value })} /></Field>
            </div>
          </>)}
          {action === "settle" && (
            <Field label={cl.fields.settled}><Input type="number" min={0} step="0.01" value={f.settled} onChange={(e) => setF({ ...f, settled: e.target.value })} autoFocus /></Field>
          )}
          <Field label={cl.fields.note}><Input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!valid || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{labelMap[action]}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}
