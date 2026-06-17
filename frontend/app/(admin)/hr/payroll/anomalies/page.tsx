"use client";

/**
 * Payroll Anomaly Detection — /hr/payroll/anomalies (AI-assisted, HITL-gated).
 *
 * Gated to payroll_admin / finance / admin. Pick a payroll run and scan it:
 * statistical rules flag suspicious payslips (net-pay swings, negative net,
 * missing deductions, outliers) and an LLM writes an advisory summary. Each
 * finding is **never auto-actioned** — a payroll admin acknowledges or dismisses
 * it (the HITL gate). Explanations are composed client-side from the numeric
 * `detail` so they stay bilingual (i18n parity). Runs offline in demo mode.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ScanLine, Check, X, Loader2, Sparkles, ShieldAlert, Info } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { payrollApi, payrollAnomalyApi, ApiError } from "@/lib/api";
import type { PayrollAnomalyInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Format integer paise as ₹ with grouping. */
function rupees(paise: number | string | undefined): string {
  const n = Number(paise ?? 0) / 100;
  return `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

function AnomaliesInner() {
  const { t, isHindi } = useI18n();
  const c = t.payrollAnomaly;
  const qc = useQueryClient();
  const [runId, setRunId] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const runs = useQuery({ queryKey: ["hr", "payroll", "runs"], queryFn: () => payrollApi.listRuns() });
  const anomalies = useQuery({
    queryKey: ["hr", "payroll", "anomalies", runId],
    queryFn: () => payrollAnomalyApi.list(runId),
    enabled: !!runId,
  });

  const scan = useMutation({
    mutationFn: () => payrollAnomalyApi.scan(runId, isHindi ? "hi" : "en"),
    onMutate: () => setError(null),
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hr", "payroll", "anomalies", runId] }),
  });

  const decide = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "acknowledge" | "dismiss" }) =>
      payrollAnomalyApi.decide(id, action),
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hr", "payroll", "anomalies", runId] }),
  });

  const summary = scan.data?.summary;

  return (
    <div className="max-w-3xl">
      <Link href="/hr/payroll" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {c.back}
      </Link>

      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
        <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{c.subtitle}</p>
      </div>

      {/* Run picker + scan */}
      <div className="flex flex-wrap items-center gap-3 mb-4">
        <select
          value={runId}
          onChange={(e) => { setRunId(e.target.value); scan.reset(); }}
          aria-label={c.selectRun}
          className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
        >
          <option value="">{runs.data?.length ? c.selectRun : c.noRuns}</option>
          {runs.data?.map((r) => (
            <option key={r.id} value={r.id}>{MONTHS[r.period_month]} {r.period_year} · {r.status}</option>
          ))}
        </select>
        <Button disabled={!runId || scan.isPending} onClick={() => scan.mutate()}>
          {scan.isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden /> : <ScanLine className="h-4 w-4 mr-2" aria-hidden />}
          {scan.isPending ? c.scanning : anomalies.data && anomalies.data.length ? c.rescan : c.scan}
        </Button>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      {/* AI summary */}
      {summary && (
        <Card className="mb-4 border-primary/30 bg-primary/5">
          <CardContent className="flex items-start gap-2 p-3">
            <Sparkles className="h-4 w-4 text-primary shrink-0 mt-0.5" aria-hidden />
            <div>
              <p className="text-xs font-semibold text-primary">{c.aiSummary}</p>
              <p className="text-sm mt-0.5">{summary}</p>
            </div>
          </CardContent>
        </Card>
      )}

      {scan.data && (
        <p className="text-xs text-muted-foreground mb-3">
          {scan.data.flagged} {c.flagged} · {scan.data.scanned_payslips} {c.scanned}
        </p>
      )}

      {/* HITL note */}
      {anomalies.data && anomalies.data.length > 0 && (
        <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground mb-3">
          <Info className="h-3 w-3" aria-hidden /> {c.reviewNote}
        </p>
      )}

      {/* Anomaly list */}
      {!runId ? null : anomalies.isLoading ? (
        <Skeleton className="h-40 w-full rounded-xl" />
      ) : !anomalies.data || anomalies.data.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <ShieldAlert className="h-8 w-8" aria-hidden />
            <p className="text-sm">{scan.data ? c.clean : c.scan}</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-2">
          {anomalies.data.map((a) => (
            <AnomalyCard
              key={a.id}
              a={a}
              busy={decide.isPending}
              onDecide={(action) => decide.mutate({ id: a.id, action })}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function AnomalyCard({
  a, busy, onDecide,
}: { a: PayrollAnomalyInfo; busy: boolean; onDecide: (action: "acknowledge" | "dismiss") => void }) {
  const { t } = useI18n();
  const c = t.payrollAnomaly;
  const d = a.detail;

  const explain = (): string => {
    const net = rupees(d.net_paise);
    switch (a.anomaly_type) {
      case "net_pay_swing": {
        const pctNum = Number(d.pct_change ?? 0);
        const pct = `${Math.abs(Math.round(pctNum * 100))}% ${pctNum >= 0 ? c.higher : c.lower}`;
        return c.explainSwing.replace("{net}", net).replace("{pct}", pct).replace("{prev}", rupees(d.previous_net_paise));
      }
      case "net_pay_outlier":
        return c.explainOutlier.replace("{net}", net).replace("{z}", String(d.z_score)).replace("{mean}", rupees(d.peer_mean_paise));
      case "negative_net":
        return c.explainNegative.replace("{net}", net);
      case "missing_deductions":
        return c.explainMissing.replace("{gross}", rupees(d.gross_paise));
      case "high_deduction_ratio":
        return c.explainHighDeduction
          .replace("{ded}", rupees(d.deductions_paise))
          .replace("{ratio}", `${Math.round(Number(d.ratio ?? 0) * 100)}%`)
          .replace("{gross}", rupees(d.gross_paise));
      default:
        return "";
    }
  };

  const sevVariant: "destructive" | "default" | "secondary" =
    a.severity === "high" ? "destructive" : a.severity === "medium" ? "default" : "secondary";
  const reviewed = a.status !== "flagged";

  return (
    <Card className={cn(reviewed && "opacity-70")}>
      <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Badge variant={sevVariant}>{c.severity[a.severity]}</Badge>
            <span className="font-medium text-sm">{c.types[a.anomaly_type]}</span>
            <span className="text-xs text-muted-foreground">· {a.employee_name}</span>
          </div>
          <p className="text-sm text-muted-foreground mt-1">{explain()}</p>
        </div>
        {reviewed ? (
          <Badge variant="secondary">{a.status === "acknowledged" ? c.acknowledged : c.dismissed}</Badge>
        ) : (
          <div className="flex gap-2 shrink-0">
            <Button size="sm" disabled={busy} onClick={() => onDecide("acknowledge")}>
              <Check className="h-4 w-4 mr-1" aria-hidden /> {c.acknowledge}
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecide("dismiss")}>
              <X className="h-4 w-4 mr-1" aria-hidden /> {c.dismiss}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function PayrollAnomaliesPage() {
  return (
    <AdminGuard allow={["payroll_admin", "finance", "admin"]} portal="employee">
      <AnomaliesInner />
    </AdminGuard>
  );
}
