"use client";

/**
 * Leadership Analytics — /analytics (AI analytics platform MVP).
 *
 * Redesigned for the MVP presentation into a premium, scannable enterprise
 * dashboard. Four surfaces sit behind a sticky filter bar (branch · specialty
 * · period) and a tab rail:
 *
 *   • Overview  — KPI row + admissions trend + demographics + specialty mix.
 *   • Patients  — patient demographics analytics + a sortable/filterable
 *                 Patient Records table (simulated `patient_detail`).
 *   • Staffing  — doctor-distribution-by-specialty, department load /
 *                 patient-to-doctor ratio, and a Doctor Directory table
 *                 (simulated `doctor_detail`).
 *   • Ask AI    — the original bilingual, grounded, provenance-rich chat
 *                 (read-only, no mutations, no HITL gate) — unchanged.
 *
 * Gated to leadership_analytics / admin. The doctor/patient domains run on
 * deterministic synthetic data (`lib/analytics/demoData`) so the dashboard is
 * fully populated offline; swapping in a live endpoint is a drop-in change.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft, BarChart3, Languages, Users, BedDouble, Stethoscope, Activity,
  HeartPulse, UserCog, Sparkles, LayoutDashboard, Star,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

import { StatCard } from "@/components/analytics/StatCard";
import { BarChart, DonutChart, AreaChart, PALETTE } from "@/components/analytics/charts";
import { DataTable, type Column } from "@/components/analytics/DataTable";
import { AskAiPanel } from "@/components/analytics/AskAiPanel";
import {
  DOCTOR_DETAILS, PATIENT_DETAILS, BRANCHES, SPECIALTIES, DEFAULT_FILTERS,
  filterDoctors, filterPatients, ageDistribution, genderSplit, admissionsTrend,
  doctorsPerSpecialty, departmentLoad, computeKpis,
  type Filters, type DoctorDetail, type PatientDetail, type Availability, type AdmissionStatus,
} from "@/lib/analytics/demoData";

type Tab = "overview" | "patients" | "staffing" | "ask";
type Dash = ReturnType<typeof useI18n>["t"]["analytics"]["dash"];

// ── Status badges ─────────────────────────────────────────────────────────────
function AvailabilityBadge({ value }: { value: Availability }) {
  const map: Record<Availability, string> = {
    Available: "bg-green-100 text-green-700",
    "In Surgery": "bg-blue-100 text-blue-700",
    "On Leave": "bg-amber-100 text-amber-700",
    "Off Duty": "bg-muted text-muted-foreground",
  };
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium", map[value])}>
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {value}
    </span>
  );
}

function StatusBadge({ value }: { value: AdmissionStatus }) {
  const map: Record<AdmissionStatus, string> = {
    Admitted: "bg-blue-100 text-blue-700",
    Observation: "bg-amber-100 text-amber-700",
    Discharged: "bg-muted text-muted-foreground",
  };
  return (
    <span className={cn("inline-flex rounded-full px-2 py-0.5 text-xs font-medium", map[value])}>
      {value}
    </span>
  );
}

// ── Section card wrapper ──────────────────────────────────────────────────────
function Section({
  title, subtitle, icon: Icon, children, className,
}: {
  title: string;
  subtitle?: string;
  icon?: React.ElementType;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("overflow-hidden", className)}>
      <CardContent className="p-5">
        <div className="mb-4 flex items-center gap-2.5">
          {Icon && (
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Icon className="h-4 w-4" aria-hidden />
            </span>
          )}
          <div>
            <h3 className="text-sm font-semibold leading-tight">{title}</h3>
            {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
          </div>
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

function AnalyticsInner() {
  const { t, isHindi, setLang } = useI18n();
  const a = t.analytics;
  const d = a.dash;

  const [tab, setTab] = useState<Tab>("overview");
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS);

  // Derived datasets (memoised against the active filters).
  const doctors = useMemo(() => filterDoctors(DOCTOR_DETAILS, filters), [filters]);
  const patients = useMemo(() => filterPatients(PATIENT_DETAILS, filters), [filters]);
  const kpis = useMemo(() => computeKpis(doctors, patients), [doctors, patients]);
  const trend = useMemo(() => admissionsTrend(patients), [patients]);
  const ages = useMemo(() => ageDistribution(patients), [patients]);
  const genders = useMemo(() => genderSplit(patients), [patients]);
  const bySpecialty = useMemo(() => doctorsPerSpecialty(doctors), [doctors]);
  const deptLoad = useMemo(() => departmentLoad(doctors, patients), [doctors, patients]);
  const topDiagnoses = useMemo(() => {
    const counts = new Map<string, number>();
    patients.forEach((p) => counts.set(p.primaryDiagnosis, (counts.get(p.primaryDiagnosis) ?? 0) + 1));
    return Array.from(counts.entries())
      .map(([label, value]) => ({ label, value }))
      .sort((x, y) => y.value - x.value)
      .slice(0, 6);
  }, [patients]);

  const tabs: { id: Tab; label: string; icon: React.ElementType }[] = [
    { id: "overview", label: d.nav.overview, icon: LayoutDashboard },
    { id: "patients", label: d.nav.patients, icon: Users },
    { id: "staffing", label: d.nav.staffing, icon: Stethoscope },
    { id: "ask", label: d.nav.ask, icon: Sparkles },
  ];

  return (
    <div className="mx-auto max-w-7xl pb-10">
      <Link
        href="/staff-portal"
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-primary"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {a.back}
      </Link>

      {/* ── Hero header ── */}
      <div className="relative mb-5 overflow-hidden rounded-2xl border bg-gradient-to-br from-primary/10 via-card to-card p-6">
        <div className="pointer-events-none absolute -right-10 -top-10 h-40 w-40 rounded-full bg-primary/10 blur-3xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="mb-2 text-[11px] font-bold tracking-[0.2em] text-primary">{a.eyebrow}</p>
            <h1 className="flex items-center gap-2.5 text-2xl font-bold tracking-tight">
              <BarChart3 className="h-7 w-7 text-primary" aria-hidden /> {a.title}
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{a.subtitle}</p>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="success" className="gap-1.5">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
              {d.filters.liveBadge}
            </Badge>
            <Button variant="outline" size="sm" onClick={() => setLang(isHindi ? "en" : "hi")}>
              <Languages className="mr-1 h-4 w-4" aria-hidden />
              {isHindi ? "EN" : "हिन्दी"}
            </Button>
          </div>
        </div>
      </div>

      {/* ── Filter bar ── */}
      <div className="mb-5 flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3 shadow-sm">
        <FilterSelect
          label={d.filters.branch}
          value={filters.branch}
          onChange={(v) => setFilters((f) => ({ ...f, branch: v as Filters["branch"] }))}
          options={[{ value: "all", label: d.filters.allBranches }, ...BRANCHES.map((b) => ({ value: b, label: b }))]}
        />
        <FilterSelect
          label={d.filters.specialty}
          value={filters.specialty}
          onChange={(v) => setFilters((f) => ({ ...f, specialty: v as Filters["specialty"] }))}
          options={[{ value: "all", label: d.filters.allSpecialties }, ...SPECIALTIES.map((s) => ({ value: s, label: s }))]}
        />
        <FilterSelect
          label={d.filters.range}
          value={String(filters.days)}
          onChange={(v) => setFilters((f) => ({ ...f, days: Number(v) }))}
          options={[
            { value: "30", label: d.filters.last30 },
            { value: "90", label: d.filters.last90 },
            { value: "240", label: d.filters.last240 },
            { value: "0", label: d.filters.allTime },
          ]}
        />
      </div>

      {/* ── Tab rail ── */}
      <div className="mb-6 flex gap-1 overflow-x-auto rounded-xl border bg-muted/40 p-1">
        {tabs.map((tb) => (
          <button
            key={tb.id}
            onClick={() => setTab(tb.id)}
            className={cn(
              "inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium transition-all",
              tab === tb.id
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <tb.icon className="h-4 w-4" aria-hidden />
            {tb.label}
          </button>
        ))}
      </div>

      {/* ── Panels ── */}
      {tab === "overview" && (
        <OverviewPanel
          d={d} kpis={kpis} trend={trend} genders={genders} ages={ages} bySpecialty={bySpecialty}
        />
      )}
      {tab === "patients" && (
        <PatientsPanel d={d} patients={patients} ages={ages} genders={genders} trend={trend} topDiagnoses={topDiagnoses} />
      )}
      {tab === "staffing" && (
        <StaffingPanel d={d} doctors={doctors} bySpecialty={bySpecialty} deptLoad={deptLoad} kpis={kpis} />
      )}
      {tab === "ask" && <AskAiPanel />}
    </div>
  );
}

// ── Filter select ─────────────────────────────────────────────────────────────
function FilterSelect({
  label, value, onChange, options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="h-9 w-[170px]">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

// ── KPI row ───────────────────────────────────────────────────────────────────
function KpiRow({ d, kpis, trend }: { d: Dash; kpis: ReturnType<typeof computeKpis>; trend: { label: string; value: number }[] }) {
  const spark = trend.map((t) => t.value);
  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <StatCard
        label={d.kpi.totalPatients} value={kpis.totalPatients} icon={Users} accent={PALETTE[0]}
        delta={8} spark={spark}
      />
      <StatCard
        label={d.kpi.admittedNow} value={kpis.admittedNow} icon={BedDouble} accent={PALETTE[1]}
        hint={`${Math.round((kpis.admittedNow / (kpis.totalPatients || 1)) * 100)}% ${d.kpi.ofTotal}`}
      />
      <StatCard
        label={d.kpi.totalDoctors} value={kpis.totalDoctors} icon={Stethoscope} accent={PALETTE[3]}
        hint={`${kpis.availableDoctors} ${d.kpi.availableHint}`}
      />
      <StatCard
        label={d.kpi.patientsPerDoctor} value={kpis.patientsPerDoctor} icon={Activity} accent={PALETTE[2]}
        delta={-3}
      />
    </div>
  );
}

// ── Overview panel ────────────────────────────────────────────────────────────
function OverviewPanel({
  d, kpis, trend, genders, ages, bySpecialty,
}: {
  d: Dash;
  kpis: ReturnType<typeof computeKpis>;
  trend: { label: string; value: number }[];
  genders: { label: string; value: number }[];
  ages: { label: string; value: number }[];
  bySpecialty: { label: string; value: number }[];
}) {
  return (
    <div className="space-y-5 animate-fade-in">
      <KpiRow d={d} kpis={kpis} trend={trend} />
      <div className="grid gap-5 lg:grid-cols-3">
        <Section title={d.section.admissionsTrend} subtitle={d.section.admissionsTrendSub} icon={Activity} className="lg:col-span-2">
          <AreaChart data={trend} color={PALETTE[0]} />
        </Section>
        <Section title={d.section.gender} subtitle={d.section.genderSub} icon={HeartPulse}>
          <DonutChart data={genders} centerValue={kpis.totalPatients} centerLabel={d.kpi.totalPatients} />
        </Section>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Section title={d.section.ageDist} subtitle={d.section.ageDistSub} icon={Users}>
          <BarChart data={ages} color={PALETTE[1]} />
        </Section>
        <Section title={d.section.specialtyDist} subtitle={d.section.specialtyDistSub} icon={Stethoscope}>
          <BarChart data={bySpecialty} multicolor />
        </Section>
      </div>
    </div>
  );
}

// ── Patients panel ────────────────────────────────────────────────────────────
function PatientsPanel({
  d, patients, ages, genders, trend, topDiagnoses,
}: {
  d: Dash;
  patients: PatientDetail[];
  ages: { label: string; value: number }[];
  genders: { label: string; value: number }[];
  trend: { label: string; value: number }[];
  topDiagnoses: { label: string; value: number }[];
}) {
  const cols: Column<PatientDetail>[] = [
    { key: "id", header: d.patientCols.id, sortable: true, className: "font-mono text-xs text-muted-foreground" },
    {
      key: "name", header: d.patientCols.name, sortable: true,
      render: (r) => <span className="font-medium">{r.name}</span>,
    },
    { key: "age", header: d.patientCols.age, align: "right", sortable: true },
    { key: "gender", header: d.patientCols.gender, sortable: true },
    { key: "admissionDate", header: d.patientCols.admissionDate, sortable: true, className: "tabular-nums text-muted-foreground" },
    { key: "primaryDiagnosis", header: d.patientCols.diagnosis, sortable: true },
    { key: "department", header: d.patientCols.department, sortable: true, className: "text-muted-foreground" },
    { key: "branch", header: d.patientCols.branch, sortable: true },
    { key: "status", header: d.patientCols.status, sortable: true, render: (r) => <StatusBadge value={r.status} /> },
  ];

  return (
    <div className="space-y-5 animate-fade-in">
      <div className="grid gap-5 lg:grid-cols-3">
        <Section title={d.section.ageDist} subtitle={d.section.ageDistSub} icon={Users}>
          <BarChart data={ages} color={PALETTE[1]} />
        </Section>
        <Section title={d.section.gender} subtitle={d.section.genderSub} icon={HeartPulse}>
          <DonutChart data={genders} size={148} />
        </Section>
        <Section title={d.section.topDiagnoses} subtitle={d.section.topDiagnosesSub} icon={Activity}>
          <BarChart data={topDiagnoses} multicolor />
        </Section>
      </div>
      <Section title={d.section.admissionsTrend} subtitle={d.section.admissionsTrendSub} icon={Activity}>
        <AreaChart data={trend} color={PALETTE[0]} height={180} />
      </Section>
      <Section title={d.section.patientTable} subtitle={d.section.patientTableSub} icon={Users}>
        <DataTable
          columns={cols} rows={patients}
          searchKeys={["name", "id", "primaryDiagnosis", "department"]}
          searchPlaceholder={d.searchPatients}
          emptyLabel={d.noRecords}
        />
      </Section>
    </div>
  );
}

// ── Staffing panel ────────────────────────────────────────────────────────────
function StaffingPanel({
  d, doctors, bySpecialty, deptLoad, kpis,
}: {
  d: Dash;
  doctors: DoctorDetail[];
  bySpecialty: { label: string; value: number }[];
  deptLoad: ReturnType<typeof departmentLoad>;
  kpis: ReturnType<typeof computeKpis>;
}) {
  const maxRatio = Math.max(...deptLoad.map((x) => x.ratio), 1);
  const cols: Column<DoctorDetail>[] = [
    { key: "id", header: d.doctorCols.id, sortable: true, className: "font-mono text-xs text-muted-foreground" },
    {
      key: "name", header: d.doctorCols.name, sortable: true,
      render: (r) => <span className="font-medium">{r.name}</span>,
    },
    { key: "specialty", header: d.doctorCols.specialty, sortable: true },
    { key: "department", header: d.doctorCols.department, sortable: true, className: "text-muted-foreground" },
    { key: "experienceYears", header: d.doctorCols.experience, align: "right", sortable: true, render: (r) => `${r.experienceYears} ${d.kpi.yrs}` },
    { key: "branch", header: d.doctorCols.branch, sortable: true },
    { key: "patientsToday", header: d.doctorCols.load, align: "right", sortable: true },
    {
      key: "rating", header: d.doctorCols.rating, align: "right", sortable: true,
      render: (r) => (
        <span className="inline-flex items-center gap-1">
          <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" /> {r.rating}
        </span>
      ),
    },
    { key: "availability", header: d.doctorCols.availability, sortable: true, render: (r) => <AvailabilityBadge value={r.availability} /> },
  ];

  return (
    <div className="space-y-5 animate-fade-in">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label={d.kpi.totalDoctors} value={kpis.totalDoctors} icon={Stethoscope} accent={PALETTE[3]} />
        <StatCard label={d.kpi.availableDoctors} value={kpis.availableDoctors} icon={UserCog} accent={PALETTE[1]} />
        <StatCard label={d.kpi.patientsPerDoctor} value={kpis.patientsPerDoctor} icon={Activity} accent={PALETTE[2]} />
        <StatCard label={d.kpi.avgRating} value={kpis.avgRating} icon={Star} accent={PALETTE[2]} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Section title={d.section.specialtyDist} subtitle={d.section.specialtyDistSub} icon={Stethoscope}>
          <BarChart data={bySpecialty} multicolor />
        </Section>
        <Section title={d.section.deptLoad} subtitle={d.section.deptLoadSub} icon={Activity}>
          <div className="space-y-3">
            {deptLoad.map((row, i) => (
              <div key={row.department} className="grid grid-cols-[9rem_1fr_3.5rem] items-center gap-3">
                <span className="truncate text-xs font-medium text-muted-foreground" title={row.department}>
                  {row.department}
                </span>
                <div className="h-2.5 overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full transition-all duration-700"
                    style={{ width: `${(row.ratio / maxRatio) * 100}%`, backgroundColor: PALETTE[i % PALETTE.length] }}
                  />
                </div>
                <span className="text-right text-xs font-semibold tabular-nums">{row.ratio}</span>
              </div>
            ))}
            <p className="pt-1 text-[11px] text-muted-foreground">{d.ratioUnit}</p>
          </div>
        </Section>
      </div>
      <Section title={d.section.doctorTable} subtitle={d.section.doctorTableSub} icon={Stethoscope}>
        <DataTable
          columns={cols} rows={doctors}
          searchKeys={["name", "id", "specialty", "department"]}
          searchPlaceholder={d.searchDoctors}
          emptyLabel={d.noRecords}
        />
      </Section>
    </div>
  );
}

export default function AnalyticsPage() {
  return (
    <AdminGuard allow={["leadership_analytics", "admin"]} portal="analytics">
      <AnalyticsInner />
    </AdminGuard>
  );
}
