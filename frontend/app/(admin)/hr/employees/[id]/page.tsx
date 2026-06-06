"use client";

/**
 * HR Employee Detail — /hr/employees/[id] (HR programme S1).
 *
 * Gated to hr_manager / admin. Read view of the full personal file with
 * statutory IDs MASKED (the backend never returns full Aadhaar/PAN/bank),
 * staff health, licences (with expiry status) and documents.
 */

import { use } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, BadgeCheck, FileText, ShieldCheck, HeartPulse } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hrApi, type EmployeeLicenseInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2 border-b last:border-0 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium text-right break-words">{value || "—"}</span>
    </div>
  );
}

function Section({ icon: Icon, title, children }: { icon: typeof BadgeCheck; title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex items-center gap-2 mb-3">
          <Icon className="h-4 w-4 text-primary" aria-hidden />
          <h2 className="font-semibold">{title}</h2>
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

function licenceBadge(lic: EmployeeLicenseInfo, t: ReturnType<typeof useI18n>["t"]) {
  const d = lic.days_to_expiry;
  const expired = d !== null && d < 0;
  const soon = d !== null && d >= 0 && d <= 30;
  return (
    <span
      className={cn(
        "shrink-0 text-[11px] font-medium px-2 py-1 rounded-full",
        expired ? "bg-red-500/10 text-red-700" : soon ? "bg-amber-500/10 text-amber-700" : "bg-emerald-500/10 text-emerald-700",
      )}
    >
      {lic.expires_on ? `${t.hr.expires} ${lic.expires_on}` : lic.status}
    </span>
  );
}

function EmployeeDetailInner({ id }: { id: string }) {
  const { t, isHindi } = useI18n();
  const { data, isLoading } = useQuery({
    queryKey: ["hr", "employee", id],
    queryFn: () => hrApi.getEmployee(id),
    retry: false,
  });

  if (isLoading) return <Skeleton className="h-96 w-full rounded-xl" />;
  if (!data) return <p className="text-sm text-muted-foreground">{t.hr.noEmployees}</p>;

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {t.hr.back}
      </Link>

      <div className="flex flex-wrap items-center gap-3 mb-6">
        <div>
          <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{data.full_name}</h1>
          <p className="text-xs text-muted-foreground font-mono mt-1">{data.employee_code}</p>
        </div>
        <Badge variant={data.status === "active" ? "default" : "secondary"}>{data.status}</Badge>
        <Badge variant="outline">{data.employment_type}</Badge>
      </div>

      <div className="grid gap-5 sm:grid-cols-2">
        <Section icon={FileText} title={t.hr.professional}>
          <Row label={t.hr.branch} value={data.hospital_name_en} />
          <Row label={t.hr.department} value={data.department_name_en} />
          <Row label={t.hr.designation} value={data.designation_name_en} />
          <Row label={t.hr.manager} value={data.reporting_manager_name} />
          <Row label={t.hr.joined} value={data.date_of_joining} />
        </Section>

        <Section icon={FileText} title={t.hr.personal}>
          <Row label={t.hr.dob} value={data.date_of_birth} />
          <Row label={t.hr.gender} value={data.gender} />
          <Row label={t.employee.profile.bloodGroup} value={data.blood_group} />
          <Row label={t.hr.email} value={data.personal_email} />
          <Row label={t.hr.phone} value={data.personal_phone} />
        </Section>

        <Section icon={ShieldCheck} title={t.hr.statutory}>
          <Row label={t.hr.uan} value={data.uan} />
          <Row label={t.hr.esic} value={data.esic_number} />
          <Row label={t.hr.pan} value={data.pan_masked} />
          <Row label={t.hr.aadhaar} value={data.aadhaar_masked} />
          <Row label={t.hr.bank} value={data.bank_account_masked} />
          <Row label={t.hr.ifsc} value={data.bank_ifsc} />
        </Section>

        <Section icon={HeartPulse} title={t.hr.staffHealth}>
          <Row label={t.hr.immunizations} value={(data.immunizations ?? []).join(", ")} />
          <Row label={t.hr.lastHealthCheck} value={data.last_health_check} />
        </Section>

        <div className="sm:col-span-2">
          <Section icon={BadgeCheck} title={t.hr.licenses}>
            {data.licenses.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t.hr.noLicenses}</p>
            ) : (
              data.licenses.map((lic) => (
                <div key={lic.id} className="flex items-center justify-between gap-3 py-2.5 border-b last:border-0">
                  <div className="min-w-0">
                    <p className="text-sm font-medium truncate">
                      {lic.license_type.toUpperCase()} · {lic.license_number ?? "—"}
                    </p>
                    <p className="text-xs text-muted-foreground truncate">{lic.issuing_authority ?? ""}</p>
                  </div>
                  {licenceBadge(lic, t)}
                </div>
              ))
            )}
          </Section>
        </div>
      </div>
    </div>
  );
}

export default function HREmployeeDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <EmployeeDetailInner id={id} />
    </AdminGuard>
  );
}
