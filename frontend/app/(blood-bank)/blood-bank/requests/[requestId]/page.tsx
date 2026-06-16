"use client";

/**
 * Request workspace — the clinical transfusion loop (Phase 2).
 *
 * Drives one request end-to-end: reserve compatible units → per-unit crossmatch
 * (technician enters result, officer HITL accept/reject) → issue → bedside
 * transfusion (start/complete/stop) → adverse-reaction report. Every mutation
 * returns the fresh request detail; the page invalidates and re-renders.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FlaskConical, Syringe, AlertTriangle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  bloodBankApi,
  type ApiError,
  type BloodCrossmatchItem,
  type BloodTransfusionItem,
  type CrossmatchMethodValue,
  type CrossmatchResultValue,
  type ReactionSeverityValue,
  type ReactionTypeValue,
} from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import {
  crossmatchResultVariant,
  crossmatchStatusVariant,
  priorityVariant,
  reactionSeverityVariant,
  requestStatusVariant,
  transfusionStatusVariant,
  unitStatusVariant,
} from "@/lib/blood-bank/bloodBankStatus";

const METHODS: CrossmatchMethodValue[] = ["immediate_spin", "coombs", "gel"];
const REACTION_TYPES: ReactionTypeValue[] = ["febrile", "allergic", "hemolytic", "anaphylactic", "taco", "trali", "other"];
const SEVERITIES: ReactionSeverityValue[] = ["mild", "moderate", "severe", "life_threatening"];

export default function RequestWorkspacePage({ params }: { params: { requestId: string } }) {
  const { requestId } = params;
  const { t } = useI18n();
  const tb = t.bloodBank;
  const qc = useQueryClient();

  const request = useQuery({
    queryKey: ["blood-bank", "request", requestId],
    queryFn: () => bloodBankApi.getRequest(requestId),
    refetchInterval: 5000,
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["blood-bank", "request", requestId] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "requests"] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "metrics"] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "units"] });
  };

  const reserve = useMutation({
    mutationFn: () => bloodBankApi.reserveUnits(requestId),
    onSuccess: (r) => { toast({ title: tb.requests.reserved.replace("{n}", String(r.reserved)) }); invalidate(); },
    onError: (e: unknown) => toast({ title: tb.requests.noStock, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  if (request.isLoading) return <Skeleton className="h-64 w-full max-w-3xl" />;
  if (request.isError || !request.data) return <p className="text-sm text-destructive">{tb.common.error}</p>;

  const r = request.data;
  const componentLabel = (c: string) => (tb.components as Record<string, string>)[c] ?? c;
  const priorityLabel = (p: string) => (tb.priority as Record<string, string>)[p] ?? p;
  const statusLabel = (s: string) => (tb.requestStatus as Record<string, string>)[s] ?? s;
  const activeUnits = r.crossmatches.filter((x) => x.unit_status !== "available").length;
  const canReserve = r.status !== "fulfilled" && r.status !== "cancelled" && activeUnits < r.units_required;

  return (
    <div className="space-y-6 max-w-3xl">
      <Link href="/blood-bank/requests" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {tb.common.back}
      </Link>

      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-2">
            {r.request_code}
            <Badge variant="destructive">{r.blood_group}</Badge>
            <Badge variant={priorityVariant(r.priority)}>{priorityLabel(r.priority)}</Badge>
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            {r.patient_name}
            {" · "}{componentLabel(r.component_type)} × {r.units_required}
            {r.indication && <> · {r.indication}</>}
          </p>
        </div>
        <Badge variant={requestStatusVariant(r.status)}>{statusLabel(r.status)}</Badge>
      </div>

      {/* Reserve */}
      {canReserve && (
        <Card className="border-red-500/30">
          <CardContent className="flex items-center justify-between gap-3 py-4">
            <p className="text-sm text-muted-foreground">{tb.crossmatch.noUnits}</p>
            <Button disabled={reserve.isPending} onClick={() => reserve.mutate()}>
              {tb.crossmatch.reserveCta}
            </Button>
          </CardContent>
        </Card>
      )}

      {/* Crossmatches */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FlaskConical className="h-4 w-4 text-red-600" aria-hidden />
            {tb.crossmatch.title}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {r.crossmatches.length === 0 ? (
            <p className="text-sm text-muted-foreground">{tb.crossmatch.noUnits}</p>
          ) : (
            r.crossmatches.map((xm) => (
              <CrossmatchCard key={xm.id} xm={xm} onDone={invalidate} />
            ))
          )}
        </CardContent>
      </Card>

      {/* Transfusions */}
      {r.transfusions.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Syringe className="h-4 w-4 text-red-600" aria-hidden />
              {tb.transfusion.title}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {r.transfusions.map((txn) => (
              <TransfusionCard key={txn.id} txn={txn} onDone={invalidate} />
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function CrossmatchCard({ xm, onDone }: { xm: BloodCrossmatchItem; onDone: () => void }) {
  const { t } = useI18n();
  const tb = t.bloodBank;

  const [method, setMethod] = useState<CrossmatchMethodValue>(xm.method);
  const [result, setResult] = useState<CrossmatchResultValue>(
    xm.result === "pending" ? "compatible" : xm.result,
  );

  const enter = useMutation({
    mutationFn: () => bloodBankApi.enterCrossmatch(xm.id, { method, result }),
    onSuccess: () => { toast({ title: tb.crossmatch.entered }); onDone(); },
    onError: (e: unknown) => toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });
  const review = useMutation({
    mutationFn: (action: "accept" | "reject") => bloodBankApi.reviewCrossmatch(xm.id, { action }),
    onSuccess: (_d, action) => { toast({ title: action === "accept" ? tb.crossmatch.accepted : tb.crossmatch.rejected }); onDone(); },
    onError: (e: unknown) => toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });
  const issue = useMutation({
    mutationFn: () => bloodBankApi.issueUnit(xm.id),
    onSuccess: () => { toast({ title: tb.crossmatch.issued }); onDone(); },
    onError: (e: unknown) => toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const methodLabel = (mv: string) => (tb.methods as Record<string, string>)[mv] ?? mv;
  const resultLabel = (rv: string) => (tb.crossmatchResult as Record<string, string>)[rv] ?? rv;
  const componentLabel = (c: string) => (tb.components as Record<string, string>)[c] ?? c;

  const needsResult = xm.status === "pending" && xm.result === "pending";
  const needsReview = xm.status === "pending" && xm.result !== "pending";
  const canIssue = xm.status === "reviewed" && xm.unit_status === "crossmatched";

  return (
    <div className="rounded-lg border p-3 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-muted-foreground">{xm.unit_number}</span>
          <Badge variant="destructive">{xm.unit_group}</Badge>
          <span className="text-xs text-muted-foreground">{componentLabel(xm.component_type)}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <Badge variant={crossmatchResultVariant(xm.result)}>{resultLabel(xm.result)}</Badge>
          <Badge variant={crossmatchStatusVariant(xm.status)}>{(tb.crossmatchStatus as Record<string, string>)[xm.status]}</Badge>
          <Badge variant={unitStatusVariant(xm.unit_status)}>{(tb.unitStatus as Record<string, string>)[xm.unit_status]}</Badge>
        </div>
      </div>

      {/* Technician: enter result */}
      {needsResult && (
        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="text-xs text-muted-foreground">{tb.crossmatch.method}</label>
            <select value={method} onChange={(e) => setMethod(e.target.value as CrossmatchMethodValue)} className="mt-1 h-9 rounded-md border bg-background px-2 text-sm">
              {METHODS.map((mv) => <option key={mv} value={mv}>{methodLabel(mv)}</option>)}
            </select>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{tb.crossmatch.result}</label>
            <select value={result} onChange={(e) => setResult(e.target.value as CrossmatchResultValue)} className="mt-1 h-9 rounded-md border bg-background px-2 text-sm">
              <option value="compatible">{resultLabel("compatible")}</option>
              <option value="incompatible">{resultLabel("incompatible")}</option>
            </select>
          </div>
          <Button size="sm" disabled={enter.isPending} onClick={() => enter.mutate()}>{tb.crossmatch.submit}</Button>
        </div>
      )}

      {/* Officer: HITL review */}
      {needsReview && (
        <div className="space-y-2">
          {xm.result === "incompatible" && (
            <p className="flex items-center gap-2 rounded-md bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-600">
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden />
              {tb.crossmatch.incompatibleWarning}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="destructive" size="sm" disabled={review.isPending} onClick={() => review.mutate("reject")}>
              {tb.crossmatch.reject}
            </Button>
            <Button size="sm" disabled={xm.result === "incompatible" || review.isPending} onClick={() => review.mutate("accept")}>
              {tb.crossmatch.accept}
            </Button>
          </div>
        </div>
      )}

      {/* Issue */}
      {canIssue && (
        <div className="flex justify-end">
          <Button size="sm" disabled={issue.isPending} onClick={() => issue.mutate()}>{tb.crossmatch.issue}</Button>
        </div>
      )}
    </div>
  );
}

function TransfusionCard({ txn, onDone }: { txn: BloodTransfusionItem; onDone: () => void }) {
  const { t } = useI18n();
  const tb = t.bloodBank;
  const [showReaction, setShowReaction] = useState(false);

  const act = useMutation({
    mutationFn: (action: "start" | "complete" | "stop") => bloodBankApi.transfusionAction(txn.id, action),
    onSuccess: (_d, action) => {
      toast({ title: action === "start" ? tb.transfusion.started : action === "complete" ? tb.transfusion.completed : tb.transfusion.stopped });
      onDone();
    },
    onError: (e: unknown) => toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const statusLabel = (s: string) => (tb.transfusionStatus as Record<string, string>)[s] ?? s;
  const typeLabel = (rt: string) => (tb.reactionTypes as Record<string, string>)[rt] ?? rt;
  const sevLabel = (sv: string) => (tb.severities as Record<string, string>)[sv] ?? sv;

  return (
    <div className="rounded-lg border p-3 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-muted-foreground">{txn.transfusion_code}</span>
          <span className="text-xs text-muted-foreground">{txn.unit_number}</span>
          {txn.charge_paise != null && (
            <span className="text-xs text-muted-foreground">{tb.transfusion.charge}: ₹{(txn.charge_paise / 100).toFixed(0)}</span>
          )}
        </div>
        <Badge variant={transfusionStatusVariant(txn.status)}>{statusLabel(txn.status)}</Badge>
      </div>

      {/* Existing reactions */}
      {txn.reactions.length > 0 && (
        <div className="space-y-1">
          {txn.reactions.map((rx) => (
            <p key={rx.id} className="flex items-center gap-2 text-xs">
              <Badge variant={reactionSeverityVariant(rx.severity)}>{sevLabel(rx.severity)}</Badge>
              <span className="text-muted-foreground">{typeLabel(rx.reaction_type)}{rx.symptoms ? ` — ${rx.symptoms}` : ""}</span>
            </p>
          ))}
        </div>
      )}

      <div className="flex flex-wrap justify-end gap-2">
        {txn.status === "issued" && (
          <Button size="sm" disabled={act.isPending} onClick={() => act.mutate("start")}>{tb.transfusion.start}</Button>
        )}
        {txn.status === "started" && (
          <Button size="sm" disabled={act.isPending} onClick={() => act.mutate("complete")}>{tb.transfusion.complete}</Button>
        )}
        {(txn.status === "issued" || txn.status === "started") && (
          <Button variant="outline" size="sm" onClick={() => setShowReaction((v) => !v)}>{tb.transfusion.reportReaction}</Button>
        )}
      </div>

      {showReaction && <ReactionForm transfusionId={txn.id} onDone={() => { setShowReaction(false); onDone(); }} />}
    </div>
  );
}

function ReactionForm({ transfusionId, onDone }: { transfusionId: string; onDone: () => void }) {
  const { t } = useI18n();
  const tb = t.bloodBank;
  const [type, setType] = useState<ReactionTypeValue>("febrile");
  const [severity, setSeverity] = useState<ReactionSeverityValue>("mild");
  const [symptoms, setSymptoms] = useState("");

  const report = useMutation({
    mutationFn: () => bloodBankApi.reportReaction(transfusionId, { reaction_type: type, severity, symptoms: symptoms.trim() || undefined }),
    onSuccess: () => { toast({ title: tb.reaction.reported }); onDone(); },
    onError: (e: unknown) => toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const typeLabel = (rt: string) => (tb.reactionTypes as Record<string, string>)[rt] ?? rt;
  const sevLabel = (sv: string) => (tb.severities as Record<string, string>)[sv] ?? sv;

  return (
    <div className="rounded-md bg-accent/40 p-3 space-y-3">
      <p className="text-xs font-medium text-foreground">{tb.reaction.title}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="text-xs text-muted-foreground">{tb.reaction.type}</label>
          <select value={type} onChange={(e) => setType(e.target.value as ReactionTypeValue)} className="mt-1 h-9 w-full rounded-md border bg-background px-2 text-sm">
            {REACTION_TYPES.map((rt) => <option key={rt} value={rt}>{typeLabel(rt)}</option>)}
          </select>
        </div>
        <div>
          <label className="text-xs text-muted-foreground">{tb.reaction.severity}</label>
          <select value={severity} onChange={(e) => setSeverity(e.target.value as ReactionSeverityValue)} className="mt-1 h-9 w-full rounded-md border bg-background px-2 text-sm">
            {SEVERITIES.map((sv) => <option key={sv} value={sv}>{sevLabel(sv)}</option>)}
          </select>
        </div>
      </div>
      <div>
        <label className="text-xs text-muted-foreground">{tb.reaction.symptoms}</label>
        <Input value={symptoms} onChange={(e) => setSymptoms(e.target.value)} className="mt-1" />
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onDone}>{tb.common.cancel}</Button>
        <Button variant="destructive" size="sm" disabled={report.isPending} onClick={() => report.mutate()}>{tb.reaction.report}</Button>
      </div>
    </div>
  );
}
