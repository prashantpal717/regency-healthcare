"use client";

/**
 * HR Onboarding — /hr/onboard (HR programme S1).
 *
 * Gated to hr_manager / admin. Creates an employee record, then redirects to
 * the new personal file. Statutory IDs are intentionally NOT captured in this
 * S1 form (added with masked-input handling alongside encryption in S4).
 */

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery, useMutation } from "@tanstack/react-query";
import { ArrowLeft, Loader2, AlertCircle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hrApi, hospitalsApi, type EmployeeCreatePayload } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const EMPLOYMENT_TYPES = ["full_time", "part_time", "contract", "locum", "consultant", "intern"];
const GENDERS = ["male", "female", "other"];

const fieldCls =
  "w-full rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary";

function HROnboardInner() {
  const { t, isHindi } = useI18n();
  const router = useRouter();

  const [form, setForm] = useState<EmployeeCreatePayload>({
    full_name: "",
    hospital_id: "",
    employment_type: "full_time",
    status: "active",
  });
  const [error, setError] = useState("");

  const { data: hospitals } = useQuery({ queryKey: ["hospitals"], queryFn: () => hospitalsApi.list() });
  const { data: departments } = useQuery({
    queryKey: ["hr", "departments", form.hospital_id],
    queryFn: () => hrApi.listDepartments(form.hospital_id || undefined),
    enabled: !!form.hospital_id,
  });
  const { data: designations } = useQuery({
    queryKey: ["hr", "designations"],
    queryFn: () => hrApi.listDesignations(),
  });

  const mutation = useMutation({
    mutationFn: (payload: EmployeeCreatePayload) => hrApi.createEmployee(payload),
    onSuccess: (emp) => router.push(`/hr/employees/${emp.id}`),
    onError: () => setError(t.hr.saveFailed),
  });

  function set<K extends keyof EmployeeCreatePayload>(key: K, value: EmployeeCreatePayload[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!form.full_name.trim() || !form.hospital_id || !form.employment_type) {
      setError(t.hr.required);
      return;
    }
    // Drop empty optional strings so the backend stores nulls, not "".
    const payload: EmployeeCreatePayload = { ...form };
    (Object.keys(payload) as (keyof EmployeeCreatePayload)[]).forEach((k) => {
      if (payload[k] === "") delete payload[k];
    });
    payload.full_name = form.full_name.trim();
    payload.hospital_id = form.hospital_id;
    payload.employment_type = form.employment_type;
    mutation.mutate(payload);
  }

  return (
    <div className="max-w-2xl">
      <Link
        href="/hr"
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {t.hr.back}
      </Link>

      <h1 className={cn("text-2xl font-bold tracking-tight mb-1", isHindi && "font-hindi")}>
        {t.hr.onboardTitle}
      </h1>
      <p className="text-sm text-muted-foreground mb-6">{t.hr.onboardSubtitle}</p>

      <Card>
        <CardContent className="p-5">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="text-sm font-medium" htmlFor="full_name">{t.hr.fullName} *</label>
              <Input
                id="full_name"
                value={form.full_name}
                onChange={(e) => set("full_name", e.target.value)}
                required
                className="mt-1"
              />
            </div>

            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="text-sm font-medium" htmlFor="hospital">{t.hr.branch} *</label>
                <select
                  id="hospital"
                  value={form.hospital_id}
                  onChange={(e) => set("hospital_id", e.target.value)}
                  className={cn(fieldCls, "mt-1")}
                  required
                >
                  <option value="">{t.hr.selectBranch}</option>
                  {hospitals?.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
                </select>
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="emptype">{t.hr.employmentType} *</label>
                <select
                  id="emptype"
                  value={form.employment_type}
                  onChange={(e) => set("employment_type", e.target.value)}
                  className={cn(fieldCls, "mt-1")}
                >
                  {EMPLOYMENT_TYPES.map((v) => <option key={v} value={v}>{v}</option>)}
                </select>
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="dept">{t.hr.department}</label>
                <select
                  id="dept"
                  value={form.department_id ?? ""}
                  onChange={(e) => set("department_id", e.target.value || null)}
                  className={cn(fieldCls, "mt-1")}
                  disabled={!form.hospital_id}
                >
                  <option value="">{t.hr.selectDepartment}</option>
                  {departments?.map((d) => <option key={d.id} value={d.id}>{d.name_en}</option>)}
                </select>
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="desig">{t.hr.designation}</label>
                <select
                  id="desig"
                  value={form.designation_id ?? ""}
                  onChange={(e) => set("designation_id", e.target.value || null)}
                  className={cn(fieldCls, "mt-1")}
                >
                  <option value="">{t.hr.selectDesignation}</option>
                  {designations?.map((d) => <option key={d.id} value={d.id}>{d.name_en}</option>)}
                </select>
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="doj">{t.hr.dateOfJoining}</label>
                <Input
                  id="doj"
                  type="date"
                  value={form.date_of_joining ?? ""}
                  onChange={(e) => set("date_of_joining", e.target.value || null)}
                  className="mt-1"
                />
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="dob">{t.hr.dob}</label>
                <Input
                  id="dob"
                  type="date"
                  value={form.date_of_birth ?? ""}
                  onChange={(e) => set("date_of_birth", e.target.value || null)}
                  className="mt-1"
                />
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="gender">{t.hr.gender}</label>
                <select
                  id="gender"
                  value={form.gender ?? ""}
                  onChange={(e) => set("gender", e.target.value || null)}
                  className={cn(fieldCls, "mt-1")}
                >
                  <option value="">—</option>
                  {GENDERS.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="email">{t.hr.email}</label>
                <Input
                  id="email"
                  type="email"
                  value={form.personal_email ?? ""}
                  onChange={(e) => set("personal_email", e.target.value || null)}
                  className="mt-1"
                />
              </div>
              <div>
                <label className="text-sm font-medium" htmlFor="phone">{t.hr.phone}</label>
                <Input
                  id="phone"
                  value={form.personal_phone ?? ""}
                  onChange={(e) => set("personal_phone", e.target.value || null)}
                  className="mt-1"
                />
              </div>
            </div>

            {error && (
              <p className="text-sm text-destructive flex items-center gap-1.5" role="alert">
                <AlertCircle className="h-3.5 w-3.5" aria-hidden />
                {error}
              </p>
            )}

            <div className="flex gap-3 pt-2">
              <Button type="submit" disabled={mutation.isPending}>
                {mutation.isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                {t.hr.submit}
              </Button>
              <Button type="button" variant="ghost" asChild>
                <Link href="/hr">{t.hr.cancel}</Link>
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

export default function HROnboardPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <HROnboardInner />
    </AdminGuard>
  );
}
