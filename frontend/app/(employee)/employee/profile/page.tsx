"use client";

/**
 * ESS My Profile — /employee/profile (HR programme S1).
 *
 * Read-only view of the signed-in employee's own record + licences. Edits in
 * later phases route through an HR approval (HITL) gate, never direct writes.
 * Gracefully handles the "not yet linked to an employee record" case (404).
 */

import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, AlertTriangle, UserCircle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi, type EmployeeLicenseInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2 border-b last:border-0 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium text-right">{value ?? "—"}</span>
    </div>
  );
}

function LicenceRow({ lic, t }: { lic: EmployeeLicenseInfo; t: ReturnType<typeof useI18n>["t"] }) {
  const days = lic.days_to_expiry;
  const expired = days !== null && days < 0;
  const soon = days !== null && days >= 0 && days <= 30;
  return (
    <div className="flex items-center justify-between gap-3 py-2.5 border-b last:border-0">
      <div className="min-w-0">
        <p className="text-sm font-medium truncate">
          {lic.license_type.toUpperCase()} · {lic.license_number ?? "—"}
        </p>
        <p className="text-xs text-muted-foreground truncate">{lic.issuing_authority ?? ""}</p>
      </div>
      <span
        className={cn(
          "shrink-0 text-[11px] font-medium px-2 py-1 rounded-full",
          expired
            ? "bg-red-500/10 text-red-700"
            : soon
              ? "bg-amber-500/10 text-amber-700"
              : "bg-emerald-500/10 text-emerald-700",
        )}
      >
        {expired
          ? t.employee.profile.expired
          : `${days} ${t.employee.profile.daysLeft}`}
      </span>
    </div>
  );
}

export default function EmployeeProfilePage() {
  const { t, isHindi } = useI18n();
  const p = t.employee.profile;
  const { data, isLoading, isError } = useQuery({
    queryKey: ["employee", "me", "profile"],
    queryFn: () => employeeApi.profile(),
    retry: false,
  });

  return (
    <div className="max-w-3xl">
      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{p.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{p.subtitle}</p>
      </div>

      {isLoading && <Skeleton className="h-64 w-full rounded-xl" />}

      {isError && (
        <Card className="border-amber-500/20 bg-amber-500/5">
          <CardContent className="flex items-start gap-2.5 p-4 text-sm text-amber-900/80">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0 text-amber-600" aria-hidden />
            <span>{p.notLinked}</span>
          </CardContent>
        </Card>
      )}

      {data && (
        <div className="grid gap-5 sm:grid-cols-2">
          <Card className="sm:col-span-2">
            <CardContent className="p-5">
              <div className="flex items-center gap-3 mb-4">
                <div className="h-12 w-12 rounded-xl bg-blue-500/10 flex items-center justify-center">
                  <UserCircle className="h-6 w-6 text-blue-600" aria-hidden />
                </div>
                <div>
                  <p className="font-semibold text-lg">{data.full_name}</p>
                  <p className="text-xs text-muted-foreground">{data.employee_code}</p>
                </div>
              </div>
              <Row label={p.employmentType} value={data.employment_type} />
              <Row label={p.status} value={data.status} />
              <Row label={p.hospital} value={data.hospital_name_en} />
              <Row label={p.department} value={data.department_name_en} />
              <Row label={p.designation} value={data.designation_name_en} />
              <Row label={p.joinedOn} value={data.date_of_joining} />
              <Row label={p.bloodGroup} value={data.blood_group} />
              <Row label={p.email} value={data.personal_email} />
              <Row label={p.phone} value={data.personal_phone} />
            </CardContent>
          </Card>

          <Card className="sm:col-span-2">
            <CardContent className="p-5">
              <div className="flex items-center gap-2 mb-3">
                <BadgeCheck className="h-4 w-4 text-blue-600" aria-hidden />
                <h2 className="font-semibold">{p.licenses}</h2>
              </div>
              {data.licenses.length === 0 ? (
                <p className="text-sm text-muted-foreground">{p.noLicenses}</p>
              ) : (
                data.licenses.map((lic) => <LicenceRow key={lic.id} lic={lic} t={t} />)
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
