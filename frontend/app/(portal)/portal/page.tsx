"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Activity, Pill, FileText, Calendar, Brain,
  Heart, Droplets, Wind, Weight, TrendingUp, TrendingDown, Minus,
  Clock, AlertTriangle, Receipt, TestTube2, RefreshCw, IndianRupee,
  ArrowRight,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import {
  portalApi, billingApi, labReportsApi, patientPrescriptionsApi,
  type RiskScore, type VitalRecord, type MedicationSummary, type AppointmentSummary,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatTime } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

// ── Health score ring ─────────────────────────────────────────────────────────
function HealthScoreRing({ score }: { score: number }) {
  const r = 36;
  const circ = 2 * Math.PI * r;
  const fill = circ - (score / 100) * circ;
  const color = score >= 70 ? "#16a34a" : score >= 45 ? "#d97706" : "#dc2626";

  return (
    <div className="relative flex items-center justify-center h-24 w-24 shrink-0">
      <svg className="rotate-[-90deg]" width="96" height="96" aria-hidden>
        <circle cx="48" cy="48" r={r} fill="none" stroke="#e5e7eb" strokeWidth="8" />
        <circle
          cx="48" cy="48" r={r} fill="none" stroke={color} strokeWidth="8"
          strokeDasharray={circ} strokeDashoffset={fill}
          strokeLinecap="round"
          style={{ transition: "stroke-dashoffset 1s ease" }}
        />
      </svg>
      <span className="absolute text-2xl font-bold tabular-nums" style={{ color }}>
        {score}
      </span>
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
      <CardContent className="space-y-2">
        {scores.length === 0 && (
          <p className="text-sm text-muted-foreground">{t.portal.noRecords}</p>
        )}
        {scores.map((rs) => {
          const { variant, icon: Icon, bg } = RISK_META[rs.level];
          return (
            <div key={rs.condition} className={cn("flex items-center justify-between gap-2 rounded-lg px-3 py-2.5", bg)}>
              <span className="text-sm font-medium">{rs.condition}</span>
              <Badge variant={variant} className="gap-1 shrink-0">
                <Icon className="h-3 w-3" aria-hidden />
                {rs.level.charAt(0).toUpperCase() + rs.level.slice(1)}
              </Badge>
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
    <Card>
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
  });

  const fmt = (n: number) =>
    new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n);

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
                  {fmt(summary.total_billed).replace("₹", "")}
                </p>
              </div>
              <div className="rounded-lg bg-green-50 p-3">
                <p className="text-xs text-muted-foreground mb-0.5">Total Paid</p>
                <p className="font-semibold text-sm text-green-700 flex items-center gap-1">
                  <IndianRupee className="h-3 w-3" aria-hidden />
                  {fmt(summary.total_paid).replace("₹", "")}
                </p>
              </div>
            </div>
            {summary.outstanding > 0 && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2.5 flex items-center justify-between">
                <div>
                  <p className="text-xs text-red-600 font-medium">Outstanding</p>
                  <p className="font-bold text-red-700 text-sm">{fmt(summary.outstanding)}</p>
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

// ── Active prescriptions ──────────────────────────────────────────────────────
function ActivePrescriptionsCard({ patientId }: { patientId: string | null }) {
  const { t } = useI18n();
  const { data: prescriptions } = useQuery({
    queryKey: ["prescriptions-recent", patientId],
    queryFn: () => patientPrescriptionsApi.list(patientId!),
    enabled: !!patientId,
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
                    <span className="font-normal text-muted-foreground"> · Dr. {rx.doctor_name}</span>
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

// ── Page ──────────────────────────────────────────────────────────────────────
export default function PortalDashboardPage() {
  const { t, isHindi } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const patientId = useAppStore((s) => s.patientId);

  const { data, isLoading } = useQuery({
    queryKey: ["portal", "dashboard"],
    queryFn: portalApi.dashboard,
    enabled: isAuthenticated,
    staleTime: 60_000,
  });

  if (!isAuthenticated) return null;

  const QUICK_LINKS = [
    { href: "/portal/reports",       icon: TestTube2, label: t.portal.labReports    },
    { href: "/portal/prescriptions", icon: FileText,  label: t.portal.prescriptions },
    { href: "/portal/billing",       icon: Receipt,   label: t.portal.billing        },
    { href: "/portal/appointments",  icon: Calendar,  label: t.portal.appointments   },
    { href: "/portal/vitals",        icon: Activity,  label: t.portal.vitals         },
    { href: "/portal/medications",   icon: Pill,      label: t.portal.medications    },
  ] as const;

  return (
    <div className="space-y-6">
      {/* Page header */}
      <div>
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">
          PATIENT PORTAL
        </p>
        <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {data?.patient?.name ? `Welcome back, ${data.patient.name.split(" ")[0]}.` : t.portal.dashboard}
        </h1>
        <p className={cn("text-sm text-muted-foreground mt-1", isHindi && "font-hindi")}>
          Here's your health overview for today.
        </p>
      </div>

      {isLoading ? (
        <div className="grid gap-6 md:grid-cols-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-48 rounded-xl" />
          ))}
        </div>
      ) : (
        <>
          {/* Row 1: Health score + Vitals */}
          <div className="grid gap-6 md:grid-cols-2">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <Heart className="h-4 w-4 text-primary" aria-hidden />
                  {t.portal.healthScore}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-6">
                  {data?.patient.health_score != null ? (
                    <HealthScoreRing score={data.patient.health_score} />
                  ) : (
                    <div className="h-24 w-24 rounded-full bg-muted flex items-center justify-center text-muted-foreground text-sm shrink-0">
                      N/A
                    </div>
                  )}
                  {data?.patient.ai_summary && (
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-semibold text-muted-foreground mb-1.5 flex items-center gap-1">
                        <Brain className="h-3.5 w-3.5" aria-hidden />
                        {t.portal.aiSummary}
                      </p>
                      <p className="text-sm text-muted-foreground leading-relaxed line-clamp-4">
                        {data.patient.ai_summary}
                      </p>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>

            <VitalsCard vitals={data?.latest_vitals ?? null} />
          </div>

          {/* Row 2: Appointments + Medications */}
          <div className="grid gap-6 md:grid-cols-2">
            <UpcomingAppointmentsCard appointments={data?.upcoming_appointments ?? []} />
            <MedicationsCard meds={data?.active_medications ?? []} />
          </div>

          {/* Row 3: Billing + Lab Reports */}
          <div className="grid gap-6 md:grid-cols-2">
            <BillingSummaryCard patientId={patientId} />
            <RecentLabReportsCard patientId={patientId} />
          </div>

          {/* Row 4: Active Prescriptions + Risk Scores */}
          <div className="grid gap-6 md:grid-cols-2">
            <ActivePrescriptionsCard patientId={patientId} />
            <RiskScoresCard scores={data?.risk_scores ?? []} />
          </div>

          {/* Quick access */}
          <div>
            <h2 className="text-sm font-semibold text-muted-foreground mb-3 uppercase tracking-wider">
              Quick Access
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {QUICK_LINKS.map(({ href, icon: Icon, label }) => (
                <Link
                  key={href}
                  href={href}
                  className="group flex items-center justify-between gap-3 p-3.5 rounded-xl border bg-card hover:bg-accent hover:shadow-sm transition-all"
                >
                  <div className="flex items-center gap-3">
                    <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center group-hover:bg-primary/15 transition-colors">
                      <Icon className="h-4 w-4 text-primary" aria-hidden />
                    </div>
                    <span className="text-sm font-medium truncate">{label}</span>
                  </div>
                  <ArrowRight className="h-3.5 w-3.5 text-muted-foreground group-hover:text-primary shrink-0 transition-colors" aria-hidden />
                </Link>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
