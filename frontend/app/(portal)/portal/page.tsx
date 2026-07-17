"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import {
  Activity, Pill, FileText, Calendar, Brain,
  Heart, Droplets, Wind, Weight, TrendingUp, TrendingDown, Minus,
  Clock, AlertTriangle, Receipt, TestTube2, RefreshCw, IndianRupee,
  ArrowRight, Sparkles, BedDouble,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import {
  portalApi, billingApi, labReportsApi, patientPrescriptionsApi,
  type RiskScore, type VitalRecord, type MedicationSummary, type AppointmentSummary,
  type HealthInsightsFactor,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { FeedbackInviteCard } from "@/components/patient/FeedbackInviteCard";
import { formatDate, formatTime, formatINR } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

// ── Health score ring ─────────────────────────────────────────────────────────
// Designed to read as calm, brand-aligned, clinical-yet-friendly:
//   • Score 80+ : cyan→emerald gradient (excellent, premium green)
//   • 60-79    : cyan→blue gradient    (good, brand colour)
//   • 40-59    : amber→orange (gentle)  (fair — attention but not alarm)
//   • <40      : rose (urgent only)     (concerning)
// Patient sees the brand cyan/blue most of the time — only severely
// low scores escalate to warm colours. Avoids the previous orange-at-50
// vibe which felt like a smoke alarm in a healthcare context.
function scoreThemeFor(score: number) {
  if (score >= 80) return {
    stops: ["#06b6d4", "#10b981"] as const,   // cyan-500 → emerald-500
    text: "text-emerald-700",
    label: "Excellent",
    pill: "bg-emerald-500/10 text-emerald-700 ring-emerald-500/20",
  };
  if (score >= 60) return {
    stops: ["#22d3ee", "#3b82f6"] as const,   // cyan-400 → blue-500
    text: "text-blue-700",
    label: "Good",
    pill: "bg-blue-500/10 text-blue-700 ring-blue-500/20",
  };
  if (score >= 40) return {
    stops: ["#fbbf24", "#f59e0b"] as const,   // amber-400 → amber-500
    text: "text-amber-700",
    label: "Fair",
    pill: "bg-amber-500/10 text-amber-700 ring-amber-500/20",
  };
  return {
    stops: ["#fb7185", "#e11d48"] as const,   // rose-400 → rose-600
    text: "text-rose-700",
    label: "Needs attention",
    pill: "bg-rose-500/10 text-rose-700 ring-rose-500/20",
  };
}

function HealthScoreRing({ score }: { score: number }) {
  const r = 44;
  const circ = 2 * Math.PI * r;
  const fill = circ - (score / 100) * circ;
  const theme = scoreThemeFor(score);
  const gradientId = `health-ring-${theme.stops[0].replace("#", "")}`;

  return (
    <div className="relative flex items-center justify-center h-28 w-28 shrink-0">
      <svg className="rotate-[-90deg]" width="112" height="112" aria-hidden>
        <defs>
          <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%"   stopColor={theme.stops[0]} />
            <stop offset="100%" stopColor={theme.stops[1]} />
          </linearGradient>
        </defs>
        {/* Track */}
        <circle cx="56" cy="56" r={r} fill="none" stroke="#eef2f7" strokeWidth="9" />
        {/* Progress */}
        <circle
          cx="56" cy="56" r={r} fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="9"
          strokeDasharray={circ}
          strokeDashoffset={fill}
          strokeLinecap="round"
          style={{ transition: "stroke-dashoffset 1.2s cubic-bezier(.65,.05,.36,1)" }}
        />
      </svg>
      <div className="absolute flex flex-col items-center leading-none">
        <span className={cn("text-3xl font-bold tabular-nums", theme.text)}>{score}</span>
        <span className="text-[9px] uppercase tracking-wider text-muted-foreground mt-0.5">/ 100</span>
      </div>
    </div>
  );
}

// ── Vitals card ───────────────────────────────────────────────────────────────
function VitalsCard({ vitals }: { vitals: VitalRecord | null }) {
  const { t } = useI18n();

  if (!vitals) {
    return (
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.vitals}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">{t.portal.noRecords}</p>
        </CardContent>
      </Card>
    );
  }

  const items = [
    vitals.bp_systolic && vitals.bp_diastolic
      ? { label: t.portal.bloodPressure, value: `${vitals.bp_systolic}/${vitals.bp_diastolic}`, unit: "mmHg", icon: Activity, color: "text-blue-600" }
      : null,
    vitals.heart_rate
      ? { label: t.portal.heartRate, value: String(vitals.heart_rate), unit: "bpm", icon: Heart, color: "text-red-500" }
      : null,
    vitals.spo2
      ? { label: t.portal.spo2, value: String(vitals.spo2), unit: "%", icon: Wind, color: "text-sky-500" }
      : null,
    vitals.blood_sugar
      ? { label: t.portal.bloodSugar, value: String(vitals.blood_sugar), unit: "mg/dL", icon: Droplets, color: "text-amber-500" }
      : null,
    vitals.weight_kg
      ? { label: t.portal.weight, value: String(vitals.weight_kg), unit: "kg", icon: Weight, color: "text-purple-500" }
      : null,
  ].filter(Boolean) as NonNullable<ReturnType<typeof items[number]>>[];

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.vitals}
          </CardTitle>
          <Button variant="ghost" size="sm" className="h-7 text-xs" asChild>
            <Link href="/portal/vitals">{t.common.viewAll}</Link>
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">{t.portal.lastRecorded}: {formatDate(vitals.recorded_at)}</p>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-3">
          {items.map(({ label, value, unit, icon: Icon, color }) => (
            <div key={label} className="flex items-center gap-2 rounded-lg bg-muted/50 p-3">
              <Icon className={cn("h-4 w-4 shrink-0", color)} aria-hidden />
              <div>
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="font-semibold text-sm">
                  {value}
                  <span className="text-xs text-muted-foreground ml-1">{unit}</span>
                </p>
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

// ── Risk scores ───────────────────────────────────────────────────────────────
const RISK_META: Record<RiskScore["level"], { variant: "success" | "warning" | "destructive"; icon: React.ElementType; bg: string }> = {
  low:      { variant: "success",     icon: TrendingDown, bg: "bg-green-50" },
  moderate: { variant: "warning",     icon: Minus,        bg: "bg-amber-50" },
  high:     { variant: "destructive", icon: TrendingUp,   bg: "bg-red-50"   },
};

// Bar colour per risk level — kept gentle (no saturated alarm reds).
const RISK_BAR: Record<RiskScore["level"], string> = {
  low:      "bg-emerald-500",
  moderate: "bg-amber-500",
  high:     "bg-rose-500",
};

function RiskScoresCard({ scores }: { scores: RiskScore[] }) {
  const { t } = useI18n();
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Brain className="h-4 w-4 text-primary" aria-hidden />
          {t.portal.riskScores}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2.5">
        {scores.length === 0 && (
          <p className="text-sm text-muted-foreground">{t.portal.noRecords}</p>
        )}
        {scores.map((rs) => {
          // Defensive fallbacks — protects against the previous schema
          // drift bug where empty pills rendered with no label.
          const label   = rs.label ?? "Risk";
          const value   = rs.value ?? 0;
          const max     = rs.max_value || 100;
          const pct     = Math.max(0, Math.min(100, Math.round((value / max) * 100)));
          const { variant, icon: Icon, bg } = RISK_META[rs.level];
          return (
            <div key={label} className={cn("rounded-lg px-3 py-2.5 space-y-1.5", bg)}>
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium text-foreground">{label}</span>
                <Badge variant={variant} className="gap-1 shrink-0">
                  <Icon className="h-3 w-3" aria-hidden />
                  {rs.level.charAt(0).toUpperCase() + rs.level.slice(1)}
                </Badge>
              </div>
              {/* Slim progress bar with the numeric value — gives the
                  patient a concrete sense of where they sit on the
                  risk spectrum rather than a label-only chip. */}
              <div className="flex items-center gap-2">
                <div className="flex-1 h-1.5 rounded-full bg-white/70 overflow-hidden">
                  <div
                    className={cn("h-full rounded-full transition-all duration-700", RISK_BAR[rs.level])}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="text-[10px] font-semibold tabular-nums text-muted-foreground shrink-0">
                  {value}/{max}
                </span>
              </div>
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}

// ── Medications card ──────────────────────────────────────────────────────────
function MedicationsCard({ meds }: { meds: MedicationSummary[] }) {
  const { t } = useI18n();
  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <Pill className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.activeMedications}
          </CardTitle>
          <Button variant="ghost" size="sm" className="h-7 text-xs" asChild>
            <Link href="/portal/medications">{t.common.viewAll}</Link>
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-1">
        {meds.length === 0 && (
          <p className="text-sm text-muted-foreground">{t.portal.noMedications}</p>
        )}
        {meds.slice(0, 3).map((med) => (
          <div key={med.id} className="flex items-center justify-between gap-2 py-2 border-b last:border-0">
            <div className="min-w-0">
              <p className="text-sm font-medium truncate">{med.name}</p>
              <p className="text-xs text-muted-foreground">{med.dosage} · {med.frequency}</p>
            </div>
            <div className="flex flex-col items-end gap-1 shrink-0">
              {med.with_food && (
                <span className="text-[11px] text-muted-foreground">{t.portal.withFood}</span>
              )}
              {med.refill_due && (
                <Badge variant="warning" className="text-[10px] gap-1">
                  <AlertTriangle className="h-2.5 w-2.5" aria-hidden />
                  {t.portal.refillDue}
                </Badge>
              )}
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

// ── Appointments card ─────────────────────────────────────────────────────────
function UpcomingAppointmentsCard({ appointments }: { appointments: AppointmentSummary[] }) {
  const { t } = useI18n();
  return (
    // ``h-full`` so the card stretches to fill the right-column wrapper
    // (`flex-1`) on the dashboard, keeping the right column flush with
    // the tall Health Insights card on the left.
    <Card className="h-full">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <Calendar className="h-4 w-4 text-primary" aria-hidden />
            {t.appointments.upcoming}
          </CardTitle>
          <Button variant="ghost" size="sm" className="h-7 text-xs" asChild>
            <Link href="/portal/appointments">{t.common.viewAll}</Link>
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-2">
        {appointments.length === 0 && (
          <p className="text-sm text-muted-foreground">{t.appointments.noAppointments}</p>
        )}
        {appointments.slice(0, 3).map((apt) => (
          <div key={apt.id} className="flex items-start gap-3 py-2 border-b last:border-0">
            <div className="h-9 w-9 rounded-xl bg-primary/10 flex items-center justify-center shrink-0">
              <Calendar className="h-4 w-4 text-primary" aria-hidden />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium truncate">{apt.doctor_name}</p>
              <p className="text-xs text-muted-foreground">{apt.specialty}</p>
              <p className="text-xs text-muted-foreground flex items-center gap-1 mt-0.5">
                <Clock className="h-3 w-3" aria-hidden />
                {formatDate(apt.appointment_date)} {t.appointments.at} {formatTime(apt.start_time)}
              </p>
            </div>
            <Badge
              variant={apt.status === "confirmed" ? "default" : "secondary"}
              className="text-[10px] shrink-0"
            >
              {t.appointments.status[apt.status]}
            </Badge>
          </div>
        ))}
        <Button className="w-full mt-2" size="sm" asChild>
          <Link href="/appointments">
            <Calendar className="h-3.5 w-3.5 mr-2" aria-hidden />
            {t.appointments.book}
          </Link>
        </Button>
      </CardContent>
    </Card>
  );
}

// ── Billing summary ───────────────────────────────────────────────────────────
function BillingSummaryCard({ patientId }: { patientId: string | null }) {
  const { t } = useI18n();
  const { data: summary } = useQuery({
    queryKey: ["billing-summary", patientId],
    queryFn: () => billingApi.summary(patientId!),
    enabled: !!patientId,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <Receipt className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.billing}
          </CardTitle>
          <Button variant="ghost" size="sm" className="h-7 text-xs" asChild>
            <Link href="/portal/billing">{t.common.viewAll}</Link>
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        {!summary ? (
          <p className="text-sm text-muted-foreground">{t.portal.noRecords}</p>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg bg-muted/50 p-3">
                <p className="text-xs text-muted-foreground mb-0.5">Total Billed</p>
                <p className="font-semibold text-sm flex items-center gap-1">
                  <IndianRupee className="h-3 w-3" aria-hidden />
                  {formatINR(summary.total_billed).replace("₹", "")}
                </p>
              </div>
              <div className="rounded-lg bg-green-50 p-3">
                <p className="text-xs text-muted-foreground mb-0.5">Total Paid</p>
                <p className="font-semibold text-sm text-green-700 flex items-center gap-1">
                  <IndianRupee className="h-3 w-3" aria-hidden />
                  {formatINR(summary.total_paid).replace("₹", "")}
                </p>
              </div>
            </div>
            {summary.outstanding > 0 && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2.5 flex items-center justify-between">
                <div>
                  <p className="text-xs text-red-600 font-medium">Outstanding</p>
                  <p className="font-bold text-red-700 text-sm">{formatINR(summary.outstanding)}</p>
                </div>
                <Badge variant="destructive" className="gap-1">
                  <AlertTriangle className="h-3 w-3" aria-hidden />
                  {summary.unpaid_count} unpaid
                </Badge>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ── Recent lab reports ────────────────────────────────────────────────────────
function RecentLabReportsCard({ patientId }: { patientId: string | null }) {
  const { t } = useI18n();
  const { data: reports } = useQuery({
    queryKey: ["lab-reports-recent", patientId],
    queryFn: () => labReportsApi.list(patientId!),
    enabled: !!patientId,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <TestTube2 className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.labReports}
          </CardTitle>
          <Button variant="ghost" size="sm" className="h-7 text-xs" asChild>
            <Link href="/portal/reports">{t.common.viewAll}</Link>
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-1">
        {!reports?.length ? (
          <p className="text-sm text-muted-foreground">{t.portal.noRecords}</p>
        ) : (
          reports.slice(0, 3).map((r) => (
            <div key={r.id} className="flex items-center justify-between py-2 border-b last:border-0">
              <div className="min-w-0">
                <p className="text-sm font-medium truncate">{r.panel_name}</p>
                <p className="text-xs text-muted-foreground">{formatDate(r.report_date)}</p>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {r.has_critical && (
                  <Badge variant="destructive" className="text-[10px] gap-1">
                    <AlertTriangle className="h-2.5 w-2.5" aria-hidden />
                    Critical
                  </Badge>
                )}
                <Badge
                  variant={r.status === "released" ? "success" : "secondary"}
                  className="text-[10px] capitalize"
                >
                  {r.status}
                </Badge>
              </div>
            </div>
          ))
        )}
      </CardContent>
    </Card>
  );
}

// ── My admission (IPD portal Phase 3) ──────────────────────────────────────
function MyAdmissionCard({ patientId }: { patientId: string | null }) {
  const { t } = useI18n();
  const { data: admission } = useQuery({
    queryKey: ["my-admission", patientId],
    queryFn: portalApi.myAdmission,
    enabled: !!patientId,
    refetchInterval: 60_000,
  });

  if (!admission) return null;

  const isActive = admission.status === "admitted";

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <BedDouble className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.myAdmission.title}
          </CardTitle>
          <Badge variant={isActive ? "default" : "secondary"} className="text-[10px]">
            {isActive ? t.portal.myAdmission.admitted : t.portal.myAdmission.discharged}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-lg bg-muted/50 p-3">
            <p className="text-xs text-muted-foreground mb-0.5">{t.portal.myAdmission.ward}</p>
            <p className="font-semibold text-sm">{admission.ward_name ?? "—"}</p>
          </div>
          <div className="rounded-lg bg-muted/50 p-3">
            <p className="text-xs text-muted-foreground mb-0.5">{t.portal.myAdmission.bed}</p>
            <p className="font-semibold text-sm">{admission.bed_number ?? "—"}</p>
          </div>
          <div className="rounded-lg bg-muted/50 p-3">
            <p className="text-xs text-muted-foreground mb-0.5">{t.portal.myAdmission.doctor}</p>
            <p className="font-semibold text-sm">{admission.doctor_name ?? "—"}</p>
          </div>
          <div className="rounded-lg bg-muted/50 p-3">
            <p className="text-xs text-muted-foreground mb-0.5">{t.portal.myAdmission.dayCount}</p>
            <p className="font-semibold text-sm">{admission.day_count}</p>
          </div>
        </div>
        {admission.billing_account_id && (
          <Button variant="outline" size="sm" className="w-full" asChild>
            <Link href="/portal/billing">{t.portal.myAdmission.viewBilling}</Link>
          </Button>
        )}
        {admission.discharge_summary_final_text && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
            <p className="text-xs font-medium text-emerald-700 mb-1">
              {t.portal.myAdmission.dischargeSummary}
            </p>
            <p className="text-sm text-emerald-900 whitespace-pre-line line-clamp-6">
              {admission.discharge_summary_final_text}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ── Active prescriptions ──────────────────────────────────────────────────────
function ActivePrescriptionsCard({ patientId }: { patientId: string | null }) {
  const { t } = useI18n();
  const { data: prescriptions } = useQuery({
    queryKey: ["prescriptions-recent", patientId],
    queryFn: () => patientPrescriptionsApi.list(patientId!),
    enabled: !!patientId,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });

  const active = prescriptions?.filter((rx) => rx.status === "active") ?? [];

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <FileText className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.prescriptions}
          </CardTitle>
          <Button variant="ghost" size="sm" className="h-7 text-xs" asChild>
            <Link href="/portal/prescriptions">{t.common.viewAll}</Link>
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-1">
        {active.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t.portal.noRecords}</p>
        ) : (
          active.slice(0, 3).map((rx) => (
            <div key={rx.id} className="flex items-center justify-between py-2 border-b last:border-0">
              <div className="min-w-0">
                <p className="text-sm font-medium truncate">
                  {rx.item_count} medication{rx.item_count !== 1 ? "s" : ""}
                  {rx.doctor_name && (
                    <span className="font-normal text-muted-foreground"> · {rx.doctor_name}</span>
                  )}
                </p>
                <p className="text-xs text-muted-foreground">{formatDate(rx.prescribed_at)}</p>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {rx.refills_remaining > 0 && (
                  <span className="text-[11px] text-muted-foreground flex items-center gap-1">
                    <RefreshCw className="h-3 w-3" aria-hidden />
                    {rx.refills_remaining}
                  </span>
                )}
                {rx.fulfillment_status && (
                  <Badge variant="outline" className="text-[10px] capitalize">
                    {rx.fulfillment_status}
                  </Badge>
                )}
              </div>
            </div>
          ))
        )}
      </CardContent>
    </Card>
  );
}

// ── Health insights (AI summary) ─────────────────────────────────────────────
//
// Wraps the Health Score ring + AI summary text + a "Refresh insights"
// button that re-streams the summary from `GET /api/patients/{id}/ai-summary`.
//
// The backend emits raw text chunks (not SSE-framed JSON), so we consume
// `res.body` as a plain ReadableStream of UTF-8 bytes and append each
// decoded chunk to local state. The stored summary on `data.patient.ai_summary`
// remains the source of truth — local state just lets the patient preview
// fresh insights without a full page refresh.

function HealthInsightsCard({
  patientId,
  healthScore,
  initialSummary,
}: {
  patientId: string | null;
  healthScore: number | null;
  initialSummary: string | null;
}) {
  const { t, isHindi } = useI18n();
  const qc = useQueryClient();
  const [summary, setSummary] = useState<string | null>(initialSummary);
  const [factors, setFactors] = useState<HealthInsightsFactor[] | null>(null);
  const [liveScore, setLiveScore] = useState<number | null>(healthScore);
  const [liveDelta, setLiveDelta] = useState<number | null>(null);
  const [streaming, setStreaming] = useState(false);

  // Keep local state in sync when the dashboard query refreshes (60 s poll
  // pulling in a fresh server-side score). Don't clobber an in-progress run.
  useEffect(() => {
    if (!streaming) {
      setSummary(initialSummary);
      setLiveScore(healthScore);
    }
  }, [initialSummary, healthScore, streaming]);

  /**
   * Run the LangGraph health-insights pipeline.
   * Returns a structured {score, delta, summary, factors} payload backed
   * by the patient's real vitals/labs/medications. The result is rendered
   * immediately and persisted server-side so subsequent dashboard loads
   * skip the placeholder state and render the latest insight on first paint.
   */
  async function regenerate() {
    if (!patientId || streaming) return;
    setStreaming(true);
    try {
      const res = await portalApi.regenerateInsights(isHindi ? "hi" : "en");
      setLiveScore(res.score);
      setLiveDelta(res.delta);
      setSummary(res.summary);
      setFactors(res.factors);
      qc.invalidateQueries({ queryKey: ["portal", "dashboard"] });
    } catch (err) {
      // Keep whatever summary we had; don't blank the card on a transient error.
    } finally {
      setStreaming(false);
    }
  }

  // First-visit auto-bootstrap — if the patient has never had insights
  // generated (or the persisted summary is missing), trigger once so the
  // card opens with real content instead of a placeholder. Guarded by
  // a ref so it never re-fires on re-renders.
  const bootstrappedRef = useRef(false);
  useEffect(() => {
    if (bootstrappedRef.current) return;
    if (!patientId) return;
    if (initialSummary && initialSummary.trim().length > 0) {
      bootstrappedRef.current = true;
      return;
    }
    bootstrappedRef.current = true;
    void regenerate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patientId, initialSummary]);

  // Resolve the score theme up-front so the header chip + ring share it.
  const theme = liveScore != null ? scoreThemeFor(liveScore) : null;

  return (
    <Card
      className={cn(
        "relative overflow-hidden transition-all duration-500",
        "bg-gradient-to-br from-white via-white to-cyan-50/60 dark:from-slate-900 dark:via-slate-900 dark:to-cyan-950/30",
        // While the AI is generating, the card gains a soft cyan glow
        // around the perimeter so users notice it's "thinking".
        streaming && "shadow-xl shadow-cyan-500/20 ring-1 ring-cyan-400/40",
      )}
    >
      {/* Subtle drifting AI orb — only when streaming. */}
      {streaming && (
        <div
          aria-hidden
          className="absolute -top-6 -right-6 h-32 w-32 rounded-full bg-cyan-400/20 blur-3xl motion-safe:animate-blob pointer-events-none"
        />
      )}

      <CardHeader className="pb-2 relative">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <div className="h-8 w-8 rounded-xl bg-gradient-to-br from-cyan-500/15 to-blue-500/15 flex items-center justify-center ring-1 ring-cyan-500/20">
              <Heart className="h-4 w-4 text-cyan-700" aria-hidden />
            </div>
            <div className="min-w-0">
              <CardTitle className="text-base leading-none">
                {t.portal.healthScore}
              </CardTitle>
              <p className="text-[10px] text-muted-foreground mt-1 flex items-center gap-1">
                <Sparkles className="h-2.5 w-2.5 text-cyan-600" aria-hidden />
                Powered by Aria AI · personalised for you
              </p>
            </div>
          </div>
          <Button
            size="sm"
            variant="ghost"
            className={cn(
              "text-xs h-8 transition-colors",
              streaming && "text-cyan-700 bg-cyan-500/5 hover:bg-cyan-500/10",
            )}
            onClick={regenerate}
            disabled={!patientId || streaming}
            aria-label={t.portal.insights.refresh}
          >
            {streaming ? (
              <Sparkles className="h-3.5 w-3.5 mr-1.5 motion-safe:animate-pulse" aria-hidden />
            ) : (
              <RefreshCw className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            )}
            {streaming ? t.portal.insights.generating : t.portal.insights.refresh}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="relative space-y-4 pt-2">
        {/* ── Top row — ring + status + delta ──────────────────────── */}
        <div className="flex items-center gap-5">
          {liveScore != null ? (
            <HealthScoreRing score={liveScore} />
          ) : (
            <div className="h-28 w-28 rounded-full bg-muted/60 flex items-center justify-center text-muted-foreground text-xs shrink-0 ring-1 ring-border">
              {streaming ? (
                <Sparkles className="h-5 w-5 text-cyan-500 motion-safe:animate-pulse" aria-hidden />
              ) : "—"}
            </div>
          )}
          <div className="flex-1 min-w-0 space-y-1.5">
            {/* Status label pill — friendlier than a raw number alone */}
            {theme && (
              <span className={cn(
                "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold ring-1",
                theme.pill,
              )}>
                <Heart className="h-2.5 w-2.5" aria-hidden />
                {theme.label}
              </span>
            )}
            <p className="text-sm text-foreground font-semibold leading-tight">
              {liveScore != null
                ? `Your current health snapshot`
                : streaming ? "Generating your personalised insight…"
                : "Welcome — generating your first insight."}
            </p>
            {/* Delta — inline, subtle, words not symbols */}
            {liveDelta != null && liveDelta !== 0 && (
              <p className="text-[11px] text-muted-foreground flex items-center gap-1">
                <span className={cn(
                  "inline-flex items-center gap-0.5 font-semibold",
                  liveDelta > 0 ? "text-emerald-600" : "text-amber-700",
                )}>
                  {liveDelta > 0 ? "▲" : "▼"} {Math.abs(liveDelta)}
                </span>
                <span>
                  {liveDelta > 0 ? "up from last reading" : "down from last reading"}
                </span>
              </p>
            )}
            {liveDelta === 0 && (
              <p className="text-[11px] text-muted-foreground">Stable since last reading</p>
            )}
          </div>
        </div>

        {/* ── AI Health Summary — quote-style, always visible ─────── */}
        <div className="relative rounded-xl bg-gradient-to-br from-cyan-50/80 via-white to-blue-50/70 dark:from-cyan-950/20 dark:via-slate-900/40 dark:to-blue-950/20 border border-cyan-200/50 dark:border-cyan-800/30 p-3.5">
          <div className="flex items-center gap-1.5 mb-1.5">
            <Brain className={cn(
              "h-3.5 w-3.5 text-cyan-600",
              streaming && "motion-safe:animate-pulse",
            )} aria-hidden />
            <p className="text-[10px] font-bold uppercase tracking-wider text-cyan-700">
              {t.portal.aiSummary}
            </p>
          </div>
          {summary && summary.trim().length > 0 ? (
            <p className="text-sm text-foreground/85 leading-relaxed">
              {summary}
              {streaming && (
                <span className="ml-0.5 inline-block w-[2px] h-3 align-middle bg-cyan-500 motion-safe:animate-pulse" />
              )}
            </p>
          ) : streaming ? (
            <div className="space-y-1.5">
              <Skeleton className="h-3 w-full" />
              <Skeleton className="h-3 w-[90%]" />
              <Skeleton className="h-3 w-[60%]" />
            </div>
          ) : (
            <p className="text-sm text-muted-foreground italic">
              {t.portal.insights.promptCta}
            </p>
          )}
        </div>

        {/* ── Factors row — softer brand-aligned chips ─────────────── */}
        {factors && factors.length > 0 && (
          <div>
            <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground mb-1.5">
              What's driving your score
            </p>
            <div className="flex flex-wrap gap-1.5">
              {factors.map((f, i) => (
                <span
                  key={i}
                  title={f.note}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ring-1 cursor-help transition-colors",
                    f.impact === "+" && "bg-emerald-50 text-emerald-700 ring-emerald-200 hover:bg-emerald-100",
                    f.impact === "-" && "bg-orange-50 text-orange-700 ring-orange-200 hover:bg-orange-100",
                    f.impact === "~" && "bg-sky-50 text-sky-700 ring-sky-200 hover:bg-sky-100",
                  )}
                >
                  <span className="text-[12px] leading-none -mt-0.5">
                    {f.impact === "+" ? "✓" : f.impact === "-" ? "!" : "·"}
                  </span>
                  {f.label}
                </span>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function PortalDashboardPage() {
  const { t, isHindi } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  // Dashboard cards that take patient_id in their URL (billing summary,
  // recent lab reports, recent prescriptions) must reflect the active
  // dependent context, not always the caregiver's own profile.
  const selfPatientId = useAppStore((s) => s.patientId);
  const acting        = useAppStore((s) => s.activeDependentId);
  const patientId     = acting ?? selfPatientId;

  const { data, isLoading } = useQuery({
    // Cache slot per caregiver context. Without ``acting`` in the key the
    // cached caregiver dashboard would render briefly on every switch to
    // a dependent, then quietly refetch — the user would see their own
    // records flash for the dependent profile.
    queryKey: ["portal", "dashboard", acting ?? "self"],
    queryFn: portalApi.dashboard,
    enabled: isAuthenticated,
    staleTime: 60_000,
    // Surface doctor-side updates (status, vitals, new prescriptions) within
    // a minute of them landing in the DB.
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });

  if (!isAuthenticated) return null;

  // Quick-access grid was removed in May 2026 — the left sidebar already
  // surfaces every link the grid duplicated (Lab Reports / Prescriptions /
  // Billing / Appointments / Vitals / Medications) so the dashboard tail
  // was pure noise and pushed the meaningful insight cards out of view.

  const firstName = data?.patient?.name?.split(" ")[0];

  return (
    <div className="space-y-6">
      <PortalPageHero
        title={firstName ? `Welcome back, ${firstName}.` : t.portal.dashboard}
        subtitle="Here's your health overview for today."
        live
      />

      {/* ── Row 0 — pending feedback banner (self-hides when none) ── */}
      <FeedbackInviteCard />

      {isLoading ? (
        <div className="grid gap-6 md:grid-cols-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-48 rounded-xl" />
          ))}
        </div>
      ) : (
        <>
          {/* ── Row 1 — Health Insights · (Vitals + Upcoming stacked) ──
              Why a stacked right column?
                • The Health Insights card grows tall when the AI summary
                  is populated (~6 lines) and shrinks when it's empty.
                • Pairing it with a single Vitals card left a big dead
                  band on the right whenever the summary was tall.
                • Stacking Vitals + Upcoming on the right fills that
                  space dynamically — CSS grid's default `items-stretch`
                  makes the right column auto-match the left column's
                  height, so the layout self-balances no matter whether
                  the summary is empty, half, or full.
          */}
          <div className="grid gap-6 md:grid-cols-2 items-stretch">
            <HealthInsightsCard
              patientId={patientId}
              healthScore={data?.patient.health_score ?? null}
              initialSummary={data?.patient.ai_summary ?? null}
            />
            <div className="flex flex-col gap-6 min-w-0">
              <VitalsCard vitals={data?.latest_vitals ?? null} />
              <div className="flex-1 min-h-0">
                <UpcomingAppointmentsCard appointments={data?.upcoming_appointments ?? []} />
              </div>
            </div>
          </div>

          {/* ── Row 2 — Medications · Active Prescriptions ──
              Active Prescriptions paired with Medications since both
              are clinician-prescribed items the patient is actively
              taking — natural grouping for the eye. */}
          <div className="grid gap-6 md:grid-cols-2">
            <MedicationsCard meds={data?.active_medications ?? []} />
            <ActivePrescriptionsCard patientId={patientId} />
          </div>

          {/* ── Row 3 — Billing · Lab Reports ── */}
          <div className="grid gap-6 md:grid-cols-2">
            <BillingSummaryCard patientId={patientId} />
            <RecentLabReportsCard patientId={patientId} />
          </div>

          {/* ── Row 3.5 — My Admission (IPD, only when populated) ── */}
          <MyAdmissionCard patientId={patientId} />

          {/* ── Row 4 — Risk Scores (only when populated) ──
              Hidden entirely when the patient has no risk scores yet so
              the dashboard doesn't end on an empty card. */}
          {(data?.risk_scores?.length ?? 0) > 0 && (
            <div className="grid gap-6 md:grid-cols-2">
              <RiskScoresCard scores={data?.risk_scores ?? []} />
            </div>
          )}
        </>
      )}
    </div>
  );
}
