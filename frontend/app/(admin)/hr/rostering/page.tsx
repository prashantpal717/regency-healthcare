"use client";

/**
 * Clinical Rostering & skill-mix safety — /hr/rostering (HR programme P3.S2).
 *
 * Gated to hr_manager / admin. Pick a ward (department) + date → a safety
 * board scoring each shift safe / understaffed / unsafe. "Unsafe" means no
 * clinician on duty holds the privilege the ward requires — the roster is
 * checked against the P3.S1 credentialing data.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CalendarRange, ShieldAlert, ShieldCheck, AlertTriangle, Users } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { rosteringApi, hrApi, hospitalsApi, type ShiftSafety } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const STATUS_VARIANT: Record<ShiftSafety["status"], "default" | "secondary" | "destructive" | "outline"> = {
  safe: "default", understaffed: "secondary", unsafe: "destructive", unconfigured: "outline",
};

function RosteringInner() {
  const { t, isHindi } = useI18n();
  const r = t.rostering;
  const [hospitalId, setHospitalId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [day, setDay] = useState(() => new Date().toISOString().slice(0, 10));

  const { data: hospitals } = useQuery({ queryKey: ["hospitals"], queryFn: () => hospitalsApi.list() });
  const { data: departments } = useQuery({
    queryKey: ["hr", "departments", hospitalId],
    queryFn: () => hrApi.listDepartments(hospitalId || undefined),
    enabled: !!hospitalId,
  });
  const safety = useQuery({
    queryKey: ["hr", "rostering", "safety", departmentId, day],
    queryFn: () => rosteringApi.safety(departmentId, day),
    enabled: !!departmentId,
  });

  const statusLabel: Record<ShiftSafety["status"], string> = {
    safe: r.safe, understaffed: r.understaffed, unsafe: r.unsafe, unconfigured: r.unconfigured,
  };

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {r.back}
      </Link>

      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{r.eyebrow}</p>
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{r.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{r.subtitle}</p>
      </div>

      {/* Ward + date pickers */}
      <div className="flex flex-wrap gap-3 mb-5">
        <select
          value={hospitalId}
          onChange={(e) => { setHospitalId(e.target.value); setDepartmentId(""); }}
          aria-label={r.ward}
          className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
        >
          <option value="">{t.hr.allBranches}</option>
          {hospitals?.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </select>
        <select
          value={departmentId}
          onChange={(e) => setDepartmentId(e.target.value)}
          aria-label={r.selectWard}
          disabled={!hospitalId}
          className="rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-50"
        >
          <option value="">{r.selectWard}</option>
          {departments?.map((d) => <option key={d.id} value={d.id}>{d.name_en}</option>)}
        </select>
        <Input
          type="date"
          value={day}
          onChange={(e) => setDay(e.target.value)}
          aria-label={r.date}
          className="w-auto"
        />
      </div>

      {!departmentId ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <CalendarRange className="h-8 w-8" aria-hidden />
            <p className="text-sm">{r.noWard}</p>
          </CardContent>
        </Card>
      ) : safety.isLoading ? (
        <Skeleton className="h-64 w-full rounded-xl" />
      ) : !safety.data ? null : (
        <>
          {/* Ward-level banner */}
          <div className={cn(
            "flex items-center gap-2 rounded-lg border p-3 text-sm mb-4",
            safety.data.safe ? "border-emerald-500/30 bg-emerald-500/5 text-emerald-700"
              : "border-destructive/30 bg-destructive/5 text-destructive",
          )}>
            {safety.data.safe ? <ShieldCheck className="h-4 w-4" aria-hidden /> : <ShieldAlert className="h-4 w-4" aria-hidden />}
            <span className="font-medium">{safety.data.safe ? r.wardSafe : r.wardUnsafe}</span>
          </div>

          <div className="space-y-3">
            {safety.data.shifts.map((s) => (
              <Card key={s.shift_id} className={cn(s.status === "unsafe" && "border-destructive/40")}>
                <CardContent className="p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-2">
                      <h3 className="font-semibold">{s.shift_name_en}</h3>
                      {s.start_time && (
                        <span className="text-xs text-muted-foreground">
                          {s.start_time.slice(0, 5)}–{s.end_time?.slice(0, 5)}
                        </span>
                      )}
                    </div>
                    <Badge variant={STATUS_VARIANT[s.status]}>{statusLabel[s.status]}</Badge>
                  </div>

                  <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    <span>{r.staff}: {s.assigned_total}/{s.min_total}</span>
                    {s.min_nurses > 0 && <span>{r.nurses}: {s.assigned_nurses}/{s.min_nurses}</span>}
                    {s.min_doctors > 0 && <span>{r.doctors}: {s.assigned_doctors}/{s.min_doctors}</span>}
                    {s.required_privilege_name_en && (
                      <span className="inline-flex items-center gap-1">
                        {r.requires}: {s.required_privilege_name_en}
                        {s.required_privilege_covered
                          ? <ShieldCheck className="h-3 w-3 text-emerald-600" aria-label={r.privilegeCovered} />
                          : <ShieldAlert className="h-3 w-3 text-destructive" aria-label={r.privilegeGap} />}
                      </span>
                    )}
                  </div>

                  {s.issues.length > 0 && (
                    <ul className="mt-2 space-y-0.5">
                      {s.issues.map((iss, i) => (
                        <li key={i} className="flex items-center gap-1.5 text-xs text-destructive">
                          <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden />
                          {iss}
                        </li>
                      ))}
                    </ul>
                  )}

                  <div className="mt-2 flex items-center gap-1.5 flex-wrap">
                    <Users className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                    {s.entries.length === 0 ? (
                      <span className="text-xs text-muted-foreground">{r.noOneRostered}</span>
                    ) : (
                      s.entries.map((e) => (
                        <Badge key={e.assignment_id} variant="outline" className="font-normal">
                          {e.employee_name}{e.is_doctor ? " · Dr" : e.is_nurse ? " · RN" : ""}
                        </Badge>
                      ))
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function HRRosteringPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <RosteringInner />
    </AdminGuard>
  );
}
