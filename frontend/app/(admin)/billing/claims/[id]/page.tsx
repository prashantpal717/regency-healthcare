"use client";

/**
 * Claim detail — /billing/claims/[id] (Epic E6)
 * Status stepper, amounts, event history, and lifecycle transition actions.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowLeft, Loader2, Check } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { billingClaimsApi, ApiError, type ClaimTransitionInput } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { statusTone } from "@/lib/billing/claimStatus";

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
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">…</CardContent></Card>
      </div>
    );
  }

  const statusLabel = (cl.status as Record<string, string>)[data.status] ?? data.status;
  const stepIdx = STEPS.indexOf(data.status as (typeof STEPS)[number]);
  const terminal = data.status === "settled" || data.status === "denied";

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
      <div className="flex items-center justify-between gap-2">
        <Link href="/billing/claims" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-4 w-4" aria-hidden /> {cl.back}
        </Link>
        <Badge variant={statusTone(data.status)}>{statusLabel}</Badge>
      </div>

      {/* Header */}
      <Card>
        <CardContent className="p-4">
          <p className="text-lg font-bold">{data.patient_name ?? "—"}</p>
          <p className="text-xs text-muted-foreground font-mono">{data.claim_number}</p>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted-foreground">
            <span>{cl.fields.payer}: {data.payer_name}</span>
            {data.policy_no && <span>{cl.fields.policy}: {data.policy_no}</span>}
            {data.member_id && <span>{cl.fields.member}: {data.member_id}</span>}
            {data.preauth_no && <span>{cl.fields.preauthNo}: {data.preauth_no}</span>}
          </div>
        </CardContent>
      </Card>

      {/* Stepper */}
      <div className="flex items-center gap-1">
        {STEPS.map((s, i) => {
          const done = stepIdx >= i && data.status !== "denied";
          return (
            <div key={s} className="flex-1 flex items-center gap-1">
              <div className="flex flex-col items-center flex-1">
                <span className={"h-6 w-6 rounded-full flex items-center justify-center text-xs " + (done ? "bg-emerald-600 text-white" : "bg-muted text-muted-foreground")}>
                  {done ? <Check className="h-3.5 w-3.5" aria-hidden /> : i + 1}
                </span>
                <span className="text-[10px] text-muted-foreground mt-1 text-center">{(cl.status as Record<string, string>)[s]}</span>
              </div>
              {i < STEPS.length - 1 && <div className={"h-0.5 flex-1 " + (stepIdx > i ? "bg-emerald-600" : "bg-muted")} />}
            </div>
          );
        })}
      </div>

      {/* Amounts */}
      <Card>
        <CardContent className="p-4">
          <h2 className="text-sm font-bold uppercase tracking-wider text-muted-foreground mb-3">{cl.amounts}</h2>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-sm">
            <Amt label={cl.fields.claimed} value={formatINR(data.claimed_paise)} />
            <Amt label={cl.fields.approved} value={formatINR(data.approved_paise)} />
            <Amt label={cl.fields.disallowed} value={formatINR(data.disallowed_paise)} />
            <Amt label={cl.fields.copay} value={formatINR(data.copay_paise)} />
            <Amt label={cl.fields.settled} value={formatINR(data.settled_paise)} strong />
          </div>
        </CardContent>
      </Card>

      {/* Actions */}
      {offered.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {offered.map((a) => (
            <Button key={a} size="sm" variant={a === "deny" ? "outline" : "default"}
              className={a === "deny" ? "text-red-600 border-red-200" : ""}
              onClick={() => setAction(a)}>
              {actionLabel[a]}
            </Button>
          ))}
        </div>
      )}

      {/* History */}
      <div>
        <h2 className="text-sm font-bold uppercase tracking-wider text-muted-foreground mb-2">{cl.history}</h2>
        <Card><CardContent className="p-4 space-y-2">
          {(data.events ?? []).map((e) => (
            <div key={e.id} className="flex items-start gap-2 text-sm">
              <Badge variant={statusTone(e.status)} className="shrink-0">{(cl.status as Record<string, string>)[e.status] ?? e.status}</Badge>
              <div className="min-w-0">
                {e.note && <p className="truncate">{e.note}</p>}
                <p className="text-xs text-muted-foreground">{new Date(e.at).toLocaleString("en-IN")}</p>
              </div>
            </div>
          ))}
        </CardContent></Card>
      </div>

      {action && (
        <ActionDialog id={id} action={action} defaultApproved={data.approved_paise} onClose={() => setAction(null)} />
      )}
    </div>
  );
}

function Amt({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={"tabular-nums " + (strong ? "font-bold" : "font-medium")}>{value}</p>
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
