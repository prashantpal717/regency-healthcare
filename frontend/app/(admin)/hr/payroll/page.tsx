"use client";

/**
 * HR Payroll — /hr/payroll (HR programme S3).
 *
 * Gated to payroll_admin / finance / admin. Run a month, list runs, finalise
 * (release to ESS), and drill into a run's payslips. Money is integer paise →
 * formatINR. Statutory deductions are added in S4.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Play, CheckCircle2, IndianRupee, Loader2, AlertCircle, FileDown, ScanLine } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { payrollApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const now = new Date();

function PayrollInner() {
  const { t, isHindi } = useI18n();
  const p = t.payroll;
  const qc = useQueryClient();
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [year, setYear] = useState(now.getFullYear());
  const [openRun, setOpenRun] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [qtr, setQtr] = useState(1);
  const q24 = useQuery({
    queryKey: ["hr", "payroll", "24q", year, qtr],
    queryFn: () => payrollApi.form24q(year, qtr),
  });

  const runs = useQuery({ queryKey: ["hr", "payroll", "runs"], queryFn: () => payrollApi.listRuns() });

  const run = useMutation({
    mutationFn: () => payrollApi.runPayroll(month, year),
    onSuccess: () => { setError(""); qc.invalidateQueries({ queryKey: ["hr", "payroll", "runs"] }); },
    onError: (e: Error) => setError(e.message?.includes("already") ? p.alreadyRun : p.runFailed),
  });
  const finalise = useMutation({
    mutationFn: (id: string) => payrollApi.finaliseRun(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hr", "payroll", "runs"] }),
  });
  const payslips = useQuery({
    queryKey: ["hr", "payroll", "payslips", openRun],
    queryFn: () => payrollApi.runPayslips(openRun as string),
    enabled: !!openRun,
  });
  const statutory = useQuery({
    queryKey: ["hr", "payroll", "statutory", openRun],
    queryFn: () => payrollApi.statutorySummary(openRun as string),
    enabled: !!openRun,
  });

  function saveText(text: string, filename: string) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }
  async function downloadEcr(runId: string) {
    saveText(await payrollApi.ecrText(runId), `ecr_${runId}.txt`);
  }
  async function downloadEsic(runId: string) {
    saveText(await payrollApi.esicCsv(runId), `esic_${runId}.csv`);
  }
  async function download24q() {
    saveText(await payrollApi.tds24qCsv(year, qtr), `24q_${year}_q${qtr}.csv`);
  }

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {t.hr.back}
      </Link>

      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{p.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{p.subtitle}</p>
        </div>
        <Button variant="outline" size="sm" asChild>
          <Link href="/hr/payroll/anomalies">
            <ScanLine className="h-4 w-4 mr-2" aria-hidden />
            {t.payrollAnomaly.title}
          </Link>
        </Button>
      </div>

      {/* Run form */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <h2 className="text-sm font-semibold mb-3">{p.runTitle}</h2>
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="text-xs font-medium" htmlFor="m">{p.month}</label>
              <Input id="m" type="number" min={1} max={12} value={month}
                onChange={(e) => setMonth(Number(e.target.value))} className="mt-1 w-24" />
            </div>
            <div>
              <label className="text-xs font-medium" htmlFor="y">{p.year}</label>
              <Input id="y" type="number" min={2000} max={2100} value={year}
                onChange={(e) => setYear(Number(e.target.value))} className="mt-1 w-28" />
            </div>
            <Button onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden /> : <Play className="h-4 w-4 mr-2" aria-hidden />}
              {p.run}
            </Button>
          </div>
          {error && (
            <p className="text-sm text-destructive flex items-center gap-1.5 mt-2" role="alert">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden />
              {error}
            </p>
          )}
        </CardContent>
      </Card>

      {/* 24Q quarterly TDS summary (S4.1) */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <h2 className="text-sm font-semibold">{t.tax.form24q}</h2>
            <div className="flex items-center gap-2">
              <span className="text-xs text-muted-foreground">{t.tax.quarter}</span>
              <select
                value={qtr}
                onChange={(e) => setQtr(Number(e.target.value))}
                aria-label={t.tax.quarter}
                className="rounded-md border bg-background px-2 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
              >
                {[1, 2, 3, 4].map((q) => <option key={q} value={q}>Q{q}</option>)}
              </select>
              <Button size="sm" variant="outline" onClick={() => download24q()}>
                <FileDown className="h-3.5 w-3.5 mr-1.5" aria-hidden />
                {t.tax.q24Csv}
              </Button>
            </div>
          </div>
          {!q24.data || q24.data.deductees.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t.tax.noForm16}</p>
          ) : (
            <>
              <p className="text-sm mb-2">
                {t.tax.totalTds}: <span className="font-semibold tabular-nums">{formatINR(q24.data.total_tds_paise)}</span>
                <span className="text-muted-foreground"> · {q24.data.financial_year}</span>
              </p>
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-muted-foreground">
                  <tr><th className="py-1 font-medium">{t.tax.employee}</th><th className="py-1 font-medium text-right">{t.tax.tds}</th></tr>
                </thead>
                <tbody>
                  {q24.data.deductees.map((d) => (
                    <tr key={d.employee_id} className="border-t">
                      <td className="py-1">{d.employee_name}</td>
                      <td className="py-1 text-right tabular-nums">{formatINR(d.tds_paise)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </CardContent>
      </Card>

      {/* Runs */}
      <h2 className="text-sm font-semibold mb-2">{p.runs}</h2>
      {runs.isLoading ? (
        <Skeleton className="h-40 w-full rounded-xl" />
      ) : !runs.data || runs.data.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <IndianRupee className="h-8 w-8" aria-hidden />
            <p className="text-sm">{p.noRuns}</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {runs.data.map((r) => (
            <Card key={r.id}>
              <CardContent className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold">{String(r.period_month).padStart(2, "0")}/{r.period_year}</p>
                    <p className="text-xs text-muted-foreground">
                      {r.employee_count} {p.employees.toLowerCase()} · {p.net}: {formatINR(r.net_total_paise)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={r.status === "finalised" ? "default" : "secondary"}>
                      {r.status === "finalised" ? p.finalised : r.status === "paid" ? p.paid : p.draft}
                    </Badge>
                    <Button size="sm" variant="ghost" onClick={() => setOpenRun(openRun === r.id ? null : r.id)}>
                      {p.viewPayslips}
                    </Button>
                    {r.status === "draft" && (
                      <Button size="sm" onClick={() => finalise.mutate(r.id)} disabled={finalise.isPending}>
                        <CheckCircle2 className="h-4 w-4 mr-1.5" aria-hidden />
                        {p.finalise}
                      </Button>
                    )}
                  </div>
                </div>

                {openRun === r.id && (
                  <div className="mt-3 border-t pt-3 space-y-4">
                    {/* Statutory summary (S4) */}
                    {statutory.data && statutory.data.items.some((i) => i.employee_paise || i.employer_paise) && (
                      <div>
                        <div className="flex items-center justify-between mb-1.5">
                          <h3 className="text-xs font-semibold text-muted-foreground">{t.statutory.summary}</h3>
                          <div className="flex gap-2">
                            <Button size="sm" variant="outline" onClick={() => downloadEcr(r.id)}>
                              <FileDown className="h-3.5 w-3.5 mr-1.5" aria-hidden />
                              {t.statutory.exportEcr}
                            </Button>
                            <Button size="sm" variant="outline" onClick={() => downloadEsic(r.id)}>
                              <FileDown className="h-3.5 w-3.5 mr-1.5" aria-hidden />
                              {t.tax.esicCsv}
                            </Button>
                          </div>
                        </div>
                        <table className="w-full text-sm">
                          <thead className="text-left text-xs text-muted-foreground">
                            <tr>
                              <th className="py-1 font-medium">{t.statutory.statute}</th>
                              <th className="py-1 font-medium text-right">{t.statutory.employee}</th>
                              <th className="py-1 font-medium text-right">{t.statutory.employer}</th>
                            </tr>
                          </thead>
                          <tbody>
                            {statutory.data.items
                              .filter((i) => i.employee_paise || i.employer_paise)
                              .map((i) => (
                                <tr key={i.code} className="border-t">
                                  <td className="py-1">{i.name_en}</td>
                                  <td className="py-1 text-right tabular-nums">{formatINR(i.employee_paise)}</td>
                                  <td className="py-1 text-right tabular-nums">{formatINR(i.employer_paise)}</td>
                                </tr>
                              ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {payslips.isLoading ? (
                      <Skeleton className="h-20 w-full" />
                    ) : (
                      <table className="w-full text-sm">
                        <thead className="text-left text-xs text-muted-foreground">
                          <tr>
                            <th className="py-1.5 font-medium">{p.employee}</th>
                            <th className="py-1.5 font-medium text-right">{p.gross}</th>
                            <th className="py-1.5 font-medium text-right">{p.deductions}</th>
                            <th className="py-1.5 font-medium text-right">{p.net}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(payslips.data ?? []).map((s) => (
                            <tr key={s.id} className="border-t">
                              <td className="py-1.5">{s.employee_name}</td>
                              <td className="py-1.5 text-right tabular-nums">{formatINR(s.gross_paise)}</td>
                              <td className="py-1.5 text-right tabular-nums">{formatINR(s.deductions_paise)}</td>
                              <td className="py-1.5 text-right tabular-nums font-medium">{formatINR(s.net_paise)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export default function HRPayrollPage() {
  return (
    <AdminGuard allow={["payroll_admin", "finance", "admin"]} portal="employee">
      <PayrollInner />
    </AdminGuard>
  );
}
