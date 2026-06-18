"use client";

/**
 * HR Employee Directory — /hr (HR programme S1).
 *
 * Gated to hr_manager / admin. Search + branch filter over the employee
 * master, linking to each personal file and the onboarding form.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Search, UserPlus, Users, ChevronRight, CalendarCheck, IndianRupee, ShieldCheck, CalendarRange, PhoneCall, UserCog, FileCheck2, Sparkles, Star, GraduationCap, Receipt, Landmark, DoorOpen, Radar } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hrApi, hospitalsApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function HRDirectoryInner() {
  const { t, isHindi } = useI18n();
  const [q, setQ] = useState("");
  const [hospitalId, setHospitalId] = useState<string>("");

  const { data: hospitals } = useQuery({
    queryKey: ["hospitals"],
    queryFn: () => hospitalsApi.list(),
  });

  const { data, isLoading } = useQuery({
    queryKey: ["hr", "employees", hospitalId, q],
    queryFn: () => hrApi.listEmployees({ hospital_id: hospitalId || undefined, q: q || undefined, size: 50 }),
  });

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4 mb-6">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{t.hr.eyebrow}</p>
          <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
            {t.hr.title}
          </h1>
          <p className="text-sm text-muted-foreground mt-2">{t.hr.subtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" asChild>
            <Link href="/hr/leave">
              <CalendarCheck className="h-4 w-4 mr-2" aria-hidden />
              {t.leave.queueTitle}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/payroll">
              <IndianRupee className="h-4 w-4 mr-2" aria-hidden />
              {t.payroll.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/payroll/anomalies">
              <Sparkles className="h-4 w-4 mr-2" aria-hidden />
              {t.payrollAnomaly.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/credentialing">
              <ShieldCheck className="h-4 w-4 mr-2" aria-hidden />
              {t.credentialing.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/rostering">
              <CalendarRange className="h-4 w-4 mr-2" aria-hidden />
              {t.rostering.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/duty">
              <PhoneCall className="h-4 w-4 mr-2" aria-hidden />
              {t.duty.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/locum">
              <UserCog className="h-4 w-4 mr-2" aria-hidden />
              {t.locum.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/nabh">
              <FileCheck2 className="h-4 w-4 mr-2" aria-hidden />
              {t.nabh.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/recruitment">
              <Sparkles className="h-4 w-4 mr-2" aria-hidden />
              {t.recruitment.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/copilot">
              <Sparkles className="h-4 w-4 mr-2" aria-hidden />
              {t.copilot.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/performance">
              <Star className="h-4 w-4 mr-2" aria-hidden />
              {t.performance.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/training">
              <GraduationCap className="h-4 w-4 mr-2" aria-hidden />
              {t.training.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/onboarding">
              <UserPlus className="h-4 w-4 mr-2" aria-hidden />
              {t.onboarding.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/reimbursements">
              <Receipt className="h-4 w-4 mr-2" aria-hidden />
              {t.reimbursements.hrTitle}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/loans">
              <Landmark className="h-4 w-4 mr-2" aria-hidden />
              {t.loans.hrTitle}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/exits">
              <DoorOpen className="h-4 w-4 mr-2" aria-hidden />
              {t.exits.title}
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/hr/attrition">
              <Radar className="h-4 w-4 mr-2" aria-hidden />
              {t.attrition.title}
            </Link>
          </Button>
          <Button asChild>
            <Link href="/hr/onboard">
              <UserPlus className="h-4 w-4 mr-2" aria-hidden />
              {t.hr.onboard}
            </Link>
          </Button>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-3 mb-5">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t.hr.search}
            className="pl-9"
          />
        </div>
        <select
          value={hospitalId}
          onChange={(e) => setHospitalId(e.target.value)}
          aria-label={t.hr.branch}
          className="rounded-md border bg-background px-3 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
        >
          <option value="">{t.hr.allBranches}</option>
          {hospitals?.map((h) => (
            <option key={h.id} value={h.id}>{h.name}</option>
          ))}
        </select>
      </div>

      {isLoading ? (
        <Skeleton className="h-72 w-full rounded-xl" />
      ) : !data || data.items.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <Users className="h-8 w-8" aria-hidden />
            <p className="text-sm">{t.hr.noEmployees}</p>
          </CardContent>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5 font-medium">{t.hr.code}</th>
                  <th className="px-4 py-2.5 font-medium">{t.hr.name}</th>
                  <th className="px-4 py-2.5 font-medium hidden sm:table-cell">{t.hr.designation}</th>
                  <th className="px-4 py-2.5 font-medium hidden md:table-cell">{t.hr.branch}</th>
                  <th className="px-4 py-2.5 font-medium">{t.hr.status}</th>
                  <th className="px-4 py-2.5" />
                </tr>
              </thead>
              <tbody>
                {data.items.map((e) => (
                  <tr key={e.id} className="border-t hover:bg-accent/40 transition-colors">
                    <td className="px-4 py-3 font-mono text-xs">{e.employee_code}</td>
                    <td className="px-4 py-3 font-medium">{e.full_name}</td>
                    <td className="px-4 py-3 hidden sm:table-cell text-muted-foreground">
                      {e.designation_name_en ?? "—"}
                    </td>
                    <td className="px-4 py-3 hidden md:table-cell text-muted-foreground">
                      {e.hospital_name_en}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={e.status === "active" ? "default" : "secondary"}>{e.status}</Badge>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        href={`/hr/employees/${e.id}`}
                        className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                      >
                        {t.hr.view}
                        <ChevronRight className="h-3.5 w-3.5" aria-hidden />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="px-4 py-2.5 text-xs text-muted-foreground border-t">
            {data.total} {t.hr.total}
          </div>
        </Card>
      )}
    </div>
  );
}

export default function HRDirectoryPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <HRDirectoryInner />
    </AdminGuard>
  );
}
