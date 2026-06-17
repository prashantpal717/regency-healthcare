"use client";

/**
 * NABH HRM Evidence Pack — /hr/nabh (HR programme A3, the moat capstone).
 *
 * Gated to hr_manager / admin. Two views: a facility-wide readiness rollup
 * (per-element compliance + the staff-gap follow-up list an NABH assessor
 * works from) and a per-employee evidence pack mapping each HRM objective
 * element to the records already captured across the ERP. Read-only — the
 * Print / Export button hands the assessor a hard copy via the browser.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ShieldCheck, Printer, Search, ChevronRight, FileCheck2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { nabhApi, hrApi, hospitalsApi } from "@/lib/api";
import type { EvidenceElement } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

type Tab = "facility" | "employee";
type Status = "compliant" | "attention" | "gap" | "not_applicable";

/** Compliance pill — maps a backend status to a colour + localized label. */
function StatusPill({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.nabh.status as Record<string, string>)[status] ?? status;
  const cls: Record<string, string> = {
    compliant: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
    attention: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
    gap: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
    not_applicable: "bg-muted text-muted-foreground",
  };
  return (
    <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium", cls[status] ?? cls.not_applicable)}>
      {label}
    </span>
  );
}

/** Build a compact, language-aware metric line for one element. */
function useMetricLine() {
  const { t } = useI18n();
  const m = t.nabh.m;
  return (code: string, metrics: Record<string, unknown>): string => {
    const n = (k: string) => Number(metrics[k] ?? 0);
    switch (code) {
      case "HRM.1": {
        const missing = (metrics.missing as string[]) ?? [];
        const base = `${n("present")}/${n("total")} ${m.fields}`;
        return missing.length ? `${base} · ${m.missing}: ${missing.join(", ")}` : base;
      }
      case "HRM.9": {
        const hc = (metrics.last_health_check as string) ?? null;
        return `${m.immunizations}: ${n("immunization_count")} · ${m.healthCheck}: ${hc ?? m.none}`;
      }
      case "HRM.CRED":
        return metrics.has_current_verified
          ? `${m.reverifyIn}: ${n("days_to_expiry")}`
          : ((metrics.latest_status as string) ?? "—");
      case "HRM.PRIV":
        return `${n("granted_count")} ${m.granted} · ${n("requested_count")} ${m.requested}`;
      case "HRM.LIC": {
        const next = (metrics.next_expiry as string) ?? null;
        const base = `${n("total")} ${m.licences} · ${n("expiring")} ${m.expiring} · ${n("expired")} ${m.expired}`;
        return next ? `${base} · ${m.nextExpiry}: ${next}` : base;
      }
      case "HRM.5":
        return `${n("total_credits")}/${n("required_credits")} ${m.credits}`
          + (n("shortfall") > 0 ? ` · ${m.shortfall}: ${n("shortfall")}` : "");
      default:
        return "";
    }
  };
}

/** A horizontal compliant/attention/gap bar for a facility element row. */
function ComplianceBar({ compliant, attention, gap }: { compliant: number; attention: number; gap: number }) {
  const total = Math.max(compliant + attention + gap, 1);
  const pct = (v: number) => `${(v / total) * 100}%`;
  return (
    <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
      <div className="bg-emerald-500" style={{ width: pct(compliant) }} />
      <div className="bg-amber-400" style={{ width: pct(attention) }} />
      <div className="bg-red-500" style={{ width: pct(gap) }} />
    </div>
  );
}

function NabhInner() {
  const { t } = useI18n();
  const c = t.nabh;
  const metricLine = useMetricLine();
  const [tab, setTab] = useState<Tab>("facility");
  const [hospitalId, setHospitalId] = useState<string>("");
  const [q, setQ] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const labelFor = (code: string) => (c.elements as Record<string, string>)[code] ?? code;
  const descFor = (code: string) => (c.elementDesc as Record<string, string>)[code] ?? "";

  const { data: hospitals } = useQuery({ queryKey: ["hospitals"], queryFn: () => hospitalsApi.list() });

  const summary = useQuery({
    queryKey: ["hr", "nabh", "summary", hospitalId],
    queryFn: () => nabhApi.summary({ hospital_id: hospitalId || undefined }),
  });

  const employees = useQuery({
    queryKey: ["hr", "employees", "nabh", q],
    queryFn: () => hrApi.listEmployees({ q: q || undefined, size: 50 }),
    enabled: tab === "employee",
  });

  const pack = useQuery({
    queryKey: ["hr", "nabh", "evidence", selectedId],
    queryFn: () => nabhApi.evidence(selectedId as string),
    enabled: !!selectedId,
  });

  const openEmployee = (id: string) => { setSelectedId(id); setTab("employee"); };

  const bandLabel = (b: string) => (c.band as Record<string, string>)[b] ?? b;
  const scoreTone = (score: number) =>
    score >= 90 ? "text-emerald-600" : score >= 70 ? "text-amber-600" : "text-red-600";

  const tabs: { key: Tab; label: string }[] = [
    { key: "facility", label: c.facilityTab },
    { key: "employee", label: c.employeeTab },
  ];

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4 print:hidden">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {c.back}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
          <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
        </div>
        <Button variant="outline" onClick={() => window.print()} className="print:hidden">
          <Printer className="h-4 w-4 mr-2" aria-hidden />
          {c.print}
        </Button>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 border-b mb-4 print:hidden">
        {tabs.map((tb) => (
          <button
            key={tb.key}
            onClick={() => setTab(tb.key)}
            className={cn(
              "px-3 py-2 text-sm font-medium border-b-2 -mb-px transition-colors",
              tab === tb.key ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {tb.label}
          </button>
        ))}
      </div>

      {/* ── Facility readiness ── */}
      {tab === "facility" && (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-3 print:hidden">
            <select
              value={hospitalId}
              onChange={(e) => setHospitalId(e.target.value)}
              aria-label={c.branch}
              className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
            >
              <option value="">{c.allBranches}</option>
              {hospitals?.map((h) => (<option key={h.id} value={h.id}>{h.name}</option>))}
            </select>
          </div>

          {summary.isLoading || !summary.data ? (
            <Skeleton className="h-72 w-full rounded-xl" />
          ) : (
            <>
              {/* Readiness headline */}
              <Card>
                <CardContent className="grid grid-cols-2 gap-4 p-5 sm:grid-cols-4">
                  <div>
                    <p className="text-xs text-muted-foreground">{c.readiness}</p>
                    <p className={cn("text-3xl font-bold", scoreTone(summary.data.readiness_score))}>
                      {summary.data.readiness_score}%
                    </p>
                  </div>
                  <Stat label={c.totalStaff} value={summary.data.total_staff} />
                  <Stat label={c.clinicalStaff} value={summary.data.clinical_staff} />
                  <Stat label={c.staffWithGaps} value={summary.data.staff_with_gaps} tone={summary.data.staff_with_gaps ? "text-red-600" : undefined} />
                </CardContent>
              </Card>

              {/* Per-element breakdown */}
              <Card>
                <CardContent className="p-0">
                  <p className="px-4 pt-4 pb-2 text-sm font-semibold">{c.elementBreakdown}</p>
                  <div className="divide-y">
                    {summary.data.elements.map((el) => (
                      <div key={el.code} className="flex items-center gap-4 px-4 py-3">
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-sm">{labelFor(el.code)}</span>
                            <span className="font-mono text-[10px] text-muted-foreground">{el.code}</span>
                            <Badge variant="secondary" className="text-[10px]">
                              {el.applies_to === "all" ? c.appliesAll : c.appliesClinical}
                            </Badge>
                          </div>
                          <div className="mt-1.5"><ComplianceBar compliant={el.compliant} attention={el.attention} gap={el.gap} /></div>
                        </div>
                        <div className="shrink-0 text-right text-xs tabular-nums">
                          <span className="text-emerald-600 font-semibold">{el.compliant}</span>
                          <span className="text-muted-foreground"> · </span>
                          <span className="text-amber-600 font-semibold">{el.attention}</span>
                          <span className="text-muted-foreground"> · </span>
                          <span className="text-red-600 font-semibold">{el.gap}</span>
                          {el.not_applicable > 0 && (
                            <span className="text-muted-foreground"> · {el.not_applicable} {c.na}</span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>

              {/* Staff gaps follow-up list */}
              <Card>
                <CardContent className="p-4">
                  <p className="text-sm font-semibold">{c.gapsTitle}</p>
                  <p className="text-xs text-muted-foreground mb-3">{c.gapsHint}</p>
                  {summary.data.gaps.length === 0 ? (
                    <div className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
                      <FileCheck2 className="h-5 w-5 text-emerald-600" aria-hidden /> {c.noGaps}
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {summary.data.gaps.map((g) => (
                        <div key={g.employee_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2">
                          <div className="min-w-0">
                            <p className="text-sm font-medium">{g.employee_name}</p>
                            <p className="text-xs text-muted-foreground">
                              <span className="font-mono">{g.employee_code}</span> · {c.gapElements}:{" "}
                              {g.gap_codes.map((code) => labelFor(code)).join(", ")}
                            </p>
                          </div>
                          <Button size="sm" variant="outline" onClick={() => openEmployee(g.employee_id)} className="print:hidden">
                            {c.view}
                            <ChevronRight className="h-3.5 w-3.5 ml-1" aria-hidden />
                          </Button>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            </>
          )}
        </div>
      )}

      {/* ── Per-employee evidence pack ── */}
      {tab === "employee" && (
        <div className="space-y-4">
          <div className="relative print:hidden">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={c.search} className="pl-9" />
          </div>

          {/* Search results */}
          {q && (
            <Card className="print:hidden">
              <CardContent className="p-0">
                {employees.isLoading ? (
                  <Skeleton className="h-24 w-full" />
                ) : !employees.data || employees.data.items.length === 0 ? (
                  <p className="p-4 text-sm text-muted-foreground">{c.noEmployees}</p>
                ) : (
                  <div className="divide-y">
                    {employees.data.items.map((e) => (
                      <button
                        key={e.id}
                        onClick={() => setSelectedId(e.id)}
                        className={cn(
                          "flex w-full items-center justify-between px-4 py-2.5 text-left text-sm hover:bg-accent/40",
                          selectedId === e.id && "bg-accent/60",
                        )}
                      >
                        <span><span className="font-medium">{e.full_name}</span> <span className="font-mono text-xs text-muted-foreground">{e.employee_code}</span></span>
                        <ChevronRight className="h-4 w-4 text-muted-foreground" aria-hidden />
                      </button>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {!selectedId ? (
            <Card>
              <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
                <ShieldCheck className="h-8 w-8" aria-hidden />
                <p className="text-sm">{c.selectEmployee}</p>
              </CardContent>
            </Card>
          ) : pack.isLoading || !pack.data ? (
            <Skeleton className="h-72 w-full rounded-xl" />
          ) : (
            <Card>
              <CardContent className="p-5">
                {/* Pack header */}
                <div className="flex flex-wrap items-start justify-between gap-3 border-b pb-4">
                  <div>
                    <p className="text-xs text-muted-foreground">{c.packTitle}</p>
                    <h2 className="text-lg font-bold">{pack.data.employee_name}</h2>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      <span className="font-mono">{pack.data.employee_code}</span>
                      {pack.data.designation && ` · ${pack.data.designation}`}
                      {pack.data.hospital && ` · ${pack.data.hospital}`}
                      {` · ${pack.data.is_clinical ? c.clinical : c.nonClinical}`}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-xs text-muted-foreground">{c.score}</p>
                    <p className={cn("text-3xl font-bold", scoreTone(pack.data.score))}>{pack.data.score}%</p>
                    <Badge variant="secondary" className="mt-1">{bandLabel(pack.data.readiness)}</Badge>
                  </div>
                </div>

                {/* Elements */}
                <div className="divide-y">
                  {pack.data.elements.map((el: EvidenceElement) => (
                    <div key={el.code} className="flex flex-wrap items-start justify-between gap-3 py-3.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-sm">{labelFor(el.code)}</span>
                          <span className="font-mono text-[10px] text-muted-foreground">{el.code}</span>
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">{descFor(el.code)}</p>
                        {el.applicable && (
                          <p className="text-xs text-foreground/80 mt-1">{metricLine(el.code, el.metrics)}</p>
                        )}
                      </div>
                      <StatusPill status={el.status as Status} />
                    </div>
                  ))}
                </div>
                <p className="text-[10px] text-muted-foreground mt-4 pt-3 border-t">
                  {c.generated}: {new Date(pack.data.generated_at).toLocaleString()}
                </p>
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={cn("text-2xl font-bold", tone)}>{value}</p>
    </div>
  );
}

export default function HRNabhPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <NabhInner />
    </AdminGuard>
  );
}
