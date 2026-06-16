"use client";

/**
 * On-Call & CME — /hr/duty (HR programme P3.S3).
 *
 * Gated to hr_manager / admin. Two tabs: the emergency on-call rota (who is
 * available to cover a ward on a date) and CME/CPD tracking (per-clinician
 * credit summary vs the renewal target — eligible / shortfall).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, PhoneCall, GraduationCap, CheckCircle2, AlertTriangle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { dutyApi, hrApi, hospitalsApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

type Tab = "oncall" | "cme";

function DutyInner() {
  const { t, isHindi } = useI18n();
  const d = t.duty;
  const [tab, setTab] = useState<Tab>("oncall");

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {d.back}
      </Link>

      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{d.eyebrow}</p>
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{d.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{d.subtitle}</p>
      </div>

      <div className="flex gap-1 border-b mb-4">
        {([["oncall", d.tabOnCall], ["cme", d.tabCme]] as [Tab, string][]).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={cn(
              "px-3 py-2 text-sm font-medium border-b-2 -mb-px transition-colors",
              tab === k ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "oncall" ? <OnCallTab /> : <CmeTab />}
    </div>
  );
}

function OnCallTab() {
  const { t } = useI18n();
  const d = t.duty;
  const [hospitalId, setHospitalId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [day, setDay] = useState(() => new Date().toISOString().slice(0, 10));

  const { data: hospitals } = useQuery({ queryKey: ["hospitals"], queryFn: () => hospitalsApi.list() });
  const { data: departments } = useQuery({
    queryKey: ["hr", "departments", hospitalId],
    queryFn: () => hrApi.listDepartments(hospitalId || undefined),
    enabled: !!hospitalId,
  });
  const oncall = useQuery({
    queryKey: ["hr", "oncall", departmentId, day],
    queryFn: () => dutyApi.listOnCall({ department_id: departmentId, date: day }),
    enabled: !!departmentId,
  });

  const roleLabel: Record<string, string> = { primary: d.primary, backup: d.backup, specialist: d.specialist };

  return (
    <>
      <div className="flex flex-wrap gap-3 mb-5">
        <select
          value={hospitalId}
          onChange={(e) => { setHospitalId(e.target.value); setDepartmentId(""); }}
          aria-label={d.ward}
          className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
        >
          <option value="">{t.hr.allBranches}</option>
          {hospitals?.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </select>
        <select
          value={departmentId}
          onChange={(e) => setDepartmentId(e.target.value)}
          aria-label={d.selectWard}
          disabled={!hospitalId}
          className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-50"
        >
          <option value="">{d.selectWard}</option>
          {departments?.map((dep) => <option key={dep.id} value={dep.id}>{dep.name_en}</option>)}
        </select>
        <Input type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label={d.date} className="w-auto" />
      </div>

      {!departmentId ? (
        <EmptyState icon={<PhoneCall className="h-8 w-8" aria-hidden />} text={d.selectWard} />
      ) : oncall.isLoading ? (
        <Skeleton className="h-32 w-full rounded-xl" />
      ) : !oncall.data || oncall.data.length === 0 ? (
        <EmptyState icon={<PhoneCall className="h-8 w-8" aria-hidden />} text={d.noOnCall} />
      ) : (
        <div className="space-y-3">
          {oncall.data.map((o) => (
            <Card key={o.id}>
              <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="flex items-center gap-3">
                  <Badge variant={o.role === "primary" ? "default" : "secondary"}>{roleLabel[o.role] ?? o.role}</Badge>
                  <span className="font-medium">{o.employee_name ?? o.employee_id}</span>
                </div>
                {o.contact_phone && (
                  <span className="inline-flex items-center gap-1.5 text-sm text-muted-foreground">
                    <PhoneCall className="h-3.5 w-3.5" aria-hidden />
                    {o.contact_phone}
                  </span>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

function CmeTab() {
  const { t } = useI18n();
  const d = t.duty;
  const [employeeId, setEmployeeId] = useState("");

  const { data: employees } = useQuery({
    queryKey: ["hr", "employees", "cme-pick"],
    queryFn: () => hrApi.listEmployees({ size: 100 }),
  });
  const summary = useQuery({
    queryKey: ["hr", "cme", "summary", employeeId],
    queryFn: () => dutyApi.cmeSummary(employeeId),
    enabled: !!employeeId,
  });

  return (
    <>
      <div className="flex flex-wrap gap-3 mb-5">
        <select
          value={employeeId}
          onChange={(e) => setEmployeeId(e.target.value)}
          aria-label={d.selectClinician}
          className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary min-w-[240px]"
        >
          <option value="">{d.selectClinician}</option>
          {employees?.items.map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}
        </select>
      </div>

      {!employeeId ? (
        <EmptyState icon={<GraduationCap className="h-8 w-8" aria-hidden />} text={d.selectClinician} />
      ) : summary.isLoading ? (
        <Skeleton className="h-48 w-full rounded-xl" />
      ) : !summary.data ? null : (
        <>
          <Card className="mb-4">
            <CardContent className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold">{d.cmeSummary}</p>
                  <p className="text-xs text-muted-foreground">{d.window}</p>
                </div>
                <div className="flex items-center gap-4 text-sm">
                  <span>{d.credits}: <b>{summary.data.total_credits}</b> / {summary.data.required_credits}</span>
                  {summary.data.eligible ? (
                    <Badge variant="default" className="gap-1">
                      <CheckCircle2 className="h-3 w-3" aria-hidden />{d.eligible}
                    </Badge>
                  ) : (
                    <Badge variant="destructive" className="gap-1">
                      <AlertTriangle className="h-3 w-3" aria-hidden />{d.shortfall}: {summary.data.shortfall}
                    </Badge>
                  )}
                </div>
              </div>
              <p className="text-[11px] text-muted-foreground mt-2 italic">{d.verifyNote}</p>
            </CardContent>
          </Card>

          {summary.data.records.length === 0 ? (
            <EmptyState icon={<GraduationCap className="h-8 w-8" aria-hidden />} text={d.noCme} />
          ) : (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">{d.activity}</th>
                      <th className="px-4 py-2.5 font-medium hidden sm:table-cell">{d.provider}</th>
                      <th className="px-4 py-2.5 font-medium">{d.category}</th>
                      <th className="px-4 py-2.5 font-medium text-right">{d.credits}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.data.records.map((r) => (
                      <tr key={r.id} className="border-t">
                        <td className="px-4 py-3 font-medium">{r.title}</td>
                        <td className="px-4 py-3 hidden sm:table-cell text-muted-foreground">{r.provider ?? "—"}</td>
                        <td className="px-4 py-3 text-muted-foreground">{r.category}</td>
                        <td className="px-4 py-3 text-right font-mono">{r.credits}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </>
  );
}

function EmptyState({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
        {icon}
        <p className="text-sm">{text}</p>
      </CardContent>
    </Card>
  );
}

export default function HRDutyPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <DutyInner />
    </AdminGuard>
  );
}
