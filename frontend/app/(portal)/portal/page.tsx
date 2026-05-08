"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Activity, Pill, FileText, Calendar, Brain,
  Heart, Droplets, Wind, Weight, TrendingUp, TrendingDown, Minus,
  Clock, AlertTriangle, ChevronRight,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { portalApi, type RiskScore, type VitalRecord, type MedicationSummary, type AppointmentSummary } from "@/lib/api";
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
    <div className="relative flex items-center justify-center h-24 w-24">
      <svg className="rotate-[-90deg]" width="96" height="96" aria-hidden>
        <circle cx="48" cy="48" r={r} fill="none" stroke="#e5e7eb" strokeWidth="8" />
        <circle
          cx="48" cy="48" r={r} fill="none" stroke={color} strokeWidth="8"
          strokeDasharray={circ} strokeDashoffset={fill}
          strokeLinecap="round"
          style={{ transition: "stroke-dashoffset 1s ease" }}
        />
      </svg>
      <span className="absolute text-2xl font-bold" style={{ color }}>
        {score}
      </span>
    </div>
  );
}

// ── Vitals card ───────────────────────────────────────────────────────────────
const VITAL_FIELDS: {
  key: keyof VitalRecord;
  labelKey: keyof ReturnType<typeof useI18n>["t"]["portal"];
  icon: React.ElementType;
  unit: string;
  format?: (v: number) => string;
}[] = [
  { key: "bp_systolic", labelKey: "bloodPressure", icon: Activity, unit: "mmHg",
    format: (_) => _ + "" }, // will be combined with diastolic separately
  { key: "heart_rate", labelKey: "heartRate", icon: Heart, unit: "bpm" },
  { key: "spo2", labelKey: "spo2", icon: Wind, unit: "%" },
  { key: "blood_sugar", labelKey: "bloodSugar", icon: Droplets, unit: "mg/dL" },
  { key: "weight_kg", labelKey: "weight", icon: Weight, unit: "kg" },
];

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

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" aria-hidden />
            {t.portal.vitals}
          </CardTitle>
          <span className="text-xs text-muted-foreground">
            {t.portal.lastRecorded}: {formatDate(vitals.recorded_at)}
          </span>
        </div>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-3">
          {vitals.bp_systolic && vitals.bp_diastolic && (
            <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-3">
              <Activity className="h-4 w-4 text-primary shrink-0" aria-hidden />
              <div>
                <p className="text-xs text-muted-foreground">{t.portal.bloodPressure}</p>
                <p className="font-semibold text-sm">
                  {vitals.bp_systolic}/{vitals.bp_diastolic}
                  <span className="text-xs text-muted-foreground ml-1">mmHg</span>
                </p>
              </div>
            </div>
          )}
          {vitals.heart_rate && (
            <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-3">
              <Heart className="h-4 w-4 text-red-500 shrink-0" aria-hidden />
              <div>
                <p className="text-xs text-muted-foreground">{t.portal.heartRate}</p>
                <p className="font-semibold text-sm">
                  {vitals.heart_rate}
                  <span className="text-xs text-muted-foreground ml-1">bpm</span>
                </p>
              </div>
            </div>
          )}
          {vitals.spo2 && (
            <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-3">
              <Wind className="h-4 w-4 text-blue-500 shrink-0" aria-hidden />
              <div>
                <p className="text-xs text-muted-foreground">{t.portal.spo2}</p>
                <p className="font-semibold text-sm">
                  {vitals.spo2}
                  <span className="text-xs text-muted-foreground ml-1">%</span>
                </p>
              </div>
            </div>
          )}
          {vitals.blood_sugar && (
            <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-3">
              <Droplets className="h-4 w-4 text-amber-500 shrink-0" aria-hidden />
              <div>
                <p className="text-xs text-muted-foreground">{t.portal.bloodSugar}</p>
                <p className="font-semibold text-sm">
                  {vitals.blood_sugar}
                  <span className="text-xs text-muted-foreground ml-1">mg/dL</span>
                </p>
              </div>
            </div>
          )}
          {vitals.weight_kg && (
            <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-3">
              <Weight className="h-4 w-4 text-purple-500 shrink-0" aria-hidden />
              <div>
                <p className="text-xs text-muted-foreground">{t.portal.weight}</p>
                <p className="font-semibold text-sm">
                  {vitals.weight_kg}
                  <span className="text-xs text-muted-foreground ml-1">kg</span>
                </p>
              </div>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

// ── Risk scores ───────────────────────────────────────────────────────────────
const RISK_VARIANT: Record<RiskScore["level"], { variant: "success" | "warning" | "destructive"; icon: React.ElementType }> = {
  low: { variant: "success", icon: TrendingDown },
  moderate: { variant: "warning", icon: Minus },
  high: { variant: "destructive", icon: TrendingUp },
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
          const { variant, icon: Icon } = RISK_VARIANT[rs.level];
          return (
            <div key={rs.condition} className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium">{rs.condition}</span>
              <Badge variant={variant} className="gap-1">
                <Icon className="h-3 w-3" aria-hidden />
                {rs.level.charAt(0).toUpperCase() + rs.level.slice(1)} ({rs.score})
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
      <CardContent className="space-y-2">
        {meds.length === 0 && (
          <p className="text-sm text-muted-foreground">{t.portal.noMedications}</p>
        )}
        {meds.slice(0, 3).map((med) => (
          <div key={med.id} className="flex items-center justify-between gap-2 py-1.5 border-b last:border-0">
            <div className="min-w-0">
              <p className="text-sm font-medium truncate">{med.name}</p>
              <p className="text-xs text-muted-foreground">{med.dosage} · {med.frequency}</p>
            </div>
            <div className="flex flex-col items-end gap-1 shrink-0">
              {med.with_food && (
                <span className="text-xs text-muted-foreground">{t.portal.withFood}</span>
              )}
              {med.refill_due && (
                <Badge variant="warning" className="text-xs">
                  <AlertTriangle className="h-2.5 w-2.5 mr-1" aria-hidden />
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
            <div className="h-8 w-8 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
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
              className="text-xs shrink-0"
            >
              {t.appointments.status[apt.status]}
            </Badge>
          </div>
        ))}
        <Button className="w-full mt-2" size="sm" asChild>
          <Link href="/appointments">
            <Calendar className="h-4 w-4 mr-2" aria-hidden />
            {t.appointments.book}
          </Link>
        </Button>
      </CardContent>
    </Card>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function PortalDashboardPage() {
  const { t, isHindi } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const mobile = useAppStore((s) => s.mobile);

  const { data, isLoading } = useQuery({
    queryKey: ["portal", "dashboard"],
    queryFn: portalApi.dashboard,
    enabled: isAuthenticated,
    staleTime: 60_000,
  });

  if (!isAuthenticated) return null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1
            className={cn("text-2xl font-bold", isHindi && "font-hindi")}
          >
            {t.portal.dashboard}
          </h1>
          {data?.patient?.name && (
            <p className="text-muted-foreground text-sm mt-0.5">
              Welcome back, <span className="font-medium">{data.patient.name}</span>
            </p>
          )}
        </div>
        <Button variant="outline" size="sm" asChild>
          <Link href="/portal/profile">
            <FileText className="h-4 w-4 mr-2" aria-hidden />
            {t.portal.profile}
          </Link>
        </Button>
      </div>

      {isLoading ? (
        <div className="grid gap-6 md:grid-cols-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-48 rounded-xl" />
          ))}
        </div>
      ) : (
        <>
          {/* Top row: Health score + Vitals */}
          <div className="grid gap-6 md:grid-cols-2">
            {/* Health Score */}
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
                    <div className="h-24 w-24 rounded-full bg-muted flex items-center justify-center text-muted-foreground text-sm">
                      N/A
                    </div>
                  )}
                  {data?.patient.ai_summary && (
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-medium text-muted-foreground mb-1 flex items-center gap-1">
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

          {/* Second row: Appointments + Medications */}
          <div className="grid gap-6 md:grid-cols-2">
            <UpcomingAppointmentsCard
              appointments={data?.upcoming_appointments ?? []}
            />
            <MedicationsCard meds={data?.active_medications ?? []} />
          </div>

          {/* Third row: Risk scores + Quick links */}
          <div className="grid gap-6 md:grid-cols-2">
            <RiskScoresCard scores={data?.risk_scores ?? []} />

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Quick Access</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {[
                  { href: "/portal/records", icon: FileText, label: t.portal.records },
                  { href: "/portal/vitals", icon: Activity, label: t.portal.vitals },
                  { href: "/appointments", icon: Calendar, label: t.appointments.book },
                ].map(({ href, icon: Icon, label }) => (
                  <Link
                    key={href}
                    href={href}
                    className="flex items-center justify-between p-3 rounded-lg border hover:bg-accent transition-colors"
                  >
                    <span className="flex items-center gap-2 text-sm font-medium">
                      <Icon className="h-4 w-4 text-primary" aria-hidden />
                      {label}
                    </span>
                    <ChevronRight className="h-4 w-4 text-muted-foreground" aria-hidden />
                  </Link>
                ))}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
