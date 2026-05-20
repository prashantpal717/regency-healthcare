"use client";

/**
 * Patient registration ("Create account") screen.
 *
 * POSTs /api/auth/patient/register with the full clinical profile. On
 * success the backend returns a TokenResponse so the new user lands in the
 * portal immediately without going through the OTP step on first login.
 *
 * Field set (matches `PatientRegisterRequest` in lib/api.ts):
 *   - Account:  mobile, password, confirm-password
 *   - Identity: full_name, date_of_birth, gender, blood_group, email
 *   - Medical:  conditions (comma list), allergies (comma list)
 *   - Optional: emergency_contact (name, relation, phone)
 *
 * The page is rendered WITHOUT the PatientShell — see the conditional in
 * `app/(portal)/layout.tsx`.
 */

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Smartphone, Lock, User, Calendar, Droplets, Mail, HeartPulse,
  AlertTriangle, Phone, Loader2, ArrowLeft,
} from "lucide-react";

import { LogoMark } from "@/components/ui/LogoMark";
import { useAppStore } from "@/lib/store";
import { patientAuthApi, type PatientRegisterRequest } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { cn } from "@/lib/utils";

type Gender = "male" | "female" | "other";

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] as const;

interface FormState {
  mobile: string;
  password: string;
  confirmPassword: string;
  fullName: string;
  dateOfBirth: string;        // ISO date (YYYY-MM-DD)
  gender: Gender | "";
  bloodGroup: string;
  email: string;
  conditions: string;          // comma-separated
  allergies: string;           // comma-separated
  emergencyName: string;
  emergencyRelation: string;
  emergencyPhone: string;
}

const EMPTY: FormState = {
  mobile: "",
  password: "",
  confirmPassword: "",
  fullName: "",
  dateOfBirth: "",
  gender: "",
  bloodGroup: "",
  email: "",
  conditions: "",
  allergies: "",
  emergencyName: "",
  emergencyRelation: "",
  emergencyPhone: "",
};

function splitCSV(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export default function PatientRegisterPage() {
  const router = useRouter();
  const setAuth = useAppStore((s) => s.setAuth);

  const [form, setForm] = useState<FormState>(EMPTY);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  function validate(): string | null {
    if (!/^\d{10}$/.test(form.mobile)) return "Mobile must be a 10-digit number.";
    if (form.password.length < 4) return "Password must be at least 4 characters.";
    if (form.password !== form.confirmPassword) return "Passwords do not match.";
    if (form.fullName.trim().length < 2) return "Please enter your full name.";
    return null;
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const msg = validate();
    if (msg) { setError(msg); return; }

    setLoading(true);
    setError("");

    const body: PatientRegisterRequest = {
      mobile: form.mobile,
      password: form.password,
      full_name: form.fullName.trim(),
      date_of_birth: form.dateOfBirth || null,
      gender: (form.gender || null) as Gender | null,
      blood_group: form.bloodGroup || null,
      email: form.email || null,
      conditions: splitCSV(form.conditions),
      allergies: splitCSV(form.allergies),
      emergency_contact: form.emergencyName || form.emergencyPhone
        ? {
            name: form.emergencyName || undefined,
            relation: form.emergencyRelation || undefined,
            phone: form.emergencyPhone || undefined,
          }
        : null,
    };

    try {
      const { access_token, refresh_token, patient_id } = await patientAuthApi.register(body);
      setAuth({
        token: access_token,
        refreshToken: refresh_token,
        mobile: form.mobile,
        patientId: patient_id ?? null,
        role: "patient",
        displayName: form.fullName.trim(),
      });
      router.replace("/portal");
    } catch (err: any) {
      const msg = typeof err?.message === "string" ? err.message : "Registration failed.";
      if (msg.includes("already exists") || msg.includes("409")) {
        setError("This mobile number is already registered. Try logging in instead.");
      } else {
        setError("Could not create your account. Please check your details and try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen px-4 py-10 bg-gradient-to-br from-blue-50/40 via-background to-background">
      <div className="max-w-xl mx-auto space-y-4">
        {/* Brand */}
        <div className="flex flex-col items-center gap-2 mb-2">
          <LogoMark size="lg" />
          <h1 className="text-xl font-bold">
            <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
            <span className="text-blue-600">HEALTH</span>
          </h1>
          <p className="text-[10px] tracking-[0.2em] uppercase text-muted-foreground">
            Patient Portal
          </p>
        </div>

        <Card>
          <CardHeader className="pb-4">
            <CardTitle className="text-lg">Create your patient account</CardTitle>
            <CardDescription>
              We use this information to build your health record and personalise your care.
            </CardDescription>
          </CardHeader>

          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-6">
              {/* Account credentials */}
              <Section title="Account" icon={Smartphone}>
                <Field label="Mobile number" htmlFor="mobile" required>
                  <div className="flex items-center gap-2">
                    <span className="h-10 px-3 inline-flex items-center rounded-md border bg-muted text-sm">+91</span>
                    <Input
                      id="mobile"
                      type="tel"
                      inputMode="numeric"
                      maxLength={10}
                      value={form.mobile}
                      onChange={(e) => update("mobile", e.target.value.replace(/\D/g, ""))}
                      placeholder="10-digit mobile"
                      required
                      autoComplete="tel-national"
                    />
                  </div>
                </Field>

                <div className="grid sm:grid-cols-2 gap-3">
                  <Field label="Password" htmlFor="password" required>
                    <PasswordInput
                      id="password"
                      value={form.password}
                      onChange={(v) => update("password", v)}
                      placeholder="Min 4 characters"
                      autoComplete="new-password"
                    />
                  </Field>
                  <Field label="Confirm password" htmlFor="confirmPassword" required>
                    <PasswordInput
                      id="confirmPassword"
                      value={form.confirmPassword}
                      onChange={(v) => update("confirmPassword", v)}
                      placeholder="Re-enter password"
                      autoComplete="new-password"
                    />
                  </Field>
                </div>
              </Section>

              {/* Identity */}
              <Section title="Personal Details" icon={User}>
                <Field label="Full name" htmlFor="fullName" required>
                  <Input
                    id="fullName"
                    value={form.fullName}
                    onChange={(e) => update("fullName", e.target.value)}
                    placeholder="e.g. Ramesh Verma"
                    required
                    autoComplete="name"
                  />
                </Field>

                <div className="grid sm:grid-cols-2 gap-3">
                  <Field label="Date of birth" htmlFor="dob" icon={Calendar}>
                    <Input
                      id="dob"
                      type="date"
                      value={form.dateOfBirth}
                      onChange={(e) => update("dateOfBirth", e.target.value)}
                      max={new Date().toISOString().split("T")[0]}
                    />
                  </Field>
                  <Field label="Gender" htmlFor="gender">
                    <select
                      id="gender"
                      value={form.gender}
                      onChange={(e) => update("gender", e.target.value as Gender | "")}
                      className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    >
                      <option value="">Select…</option>
                      <option value="male">Male</option>
                      <option value="female">Female</option>
                      <option value="other">Other</option>
                    </select>
                  </Field>
                </div>

                <div className="grid sm:grid-cols-2 gap-3">
                  <Field label="Blood group" htmlFor="bloodGroup" icon={Droplets}>
                    <select
                      id="bloodGroup"
                      value={form.bloodGroup}
                      onChange={(e) => update("bloodGroup", e.target.value)}
                      className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    >
                      <option value="">Select…</option>
                      {BLOOD_GROUPS.map((bg) => <option key={bg} value={bg}>{bg}</option>)}
                    </select>
                  </Field>
                  <Field label="Email (optional)" htmlFor="email" icon={Mail}>
                    <Input
                      id="email"
                      type="email"
                      value={form.email}
                      onChange={(e) => update("email", e.target.value)}
                      placeholder="you@example.com"
                      autoComplete="email"
                    />
                  </Field>
                </div>
              </Section>

              {/* Medical context */}
              <Section title="Medical Profile" icon={HeartPulse}>
                <Field label="Chronic conditions" htmlFor="conditions" hint="Separate multiple conditions with commas">
                  <Input
                    id="conditions"
                    value={form.conditions}
                    onChange={(e) => update("conditions", e.target.value)}
                    placeholder="e.g. Hypertension, Type 2 Diabetes"
                  />
                </Field>
                <Field label="Known allergies" htmlFor="allergies" hint="Separate multiple allergies with commas" icon={AlertTriangle}>
                  <Input
                    id="allergies"
                    value={form.allergies}
                    onChange={(e) => update("allergies", e.target.value)}
                    placeholder="e.g. Penicillin, Peanuts"
                  />
                </Field>
              </Section>

              {/* Emergency contact (optional) */}
              <Section title="Emergency Contact (optional)" icon={Phone}>
                <div className="grid sm:grid-cols-3 gap-3">
                  <Field label="Name" htmlFor="ecName">
                    <Input
                      id="ecName"
                      value={form.emergencyName}
                      onChange={(e) => update("emergencyName", e.target.value)}
                      placeholder="Contact name"
                    />
                  </Field>
                  <Field label="Relation" htmlFor="ecRelation">
                    <Input
                      id="ecRelation"
                      value={form.emergencyRelation}
                      onChange={(e) => update("emergencyRelation", e.target.value)}
                      placeholder="e.g. Spouse"
                    />
                  </Field>
                  <Field label="Phone" htmlFor="ecPhone">
                    <Input
                      id="ecPhone"
                      type="tel"
                      value={form.emergencyPhone}
                      onChange={(e) => update("emergencyPhone", e.target.value.replace(/\D/g, ""))}
                      placeholder="10-digit"
                      maxLength={10}
                    />
                  </Field>
                </div>
              </Section>

              {error && (
                <p className="text-sm text-destructive bg-destructive/5 border border-destructive/20 rounded-md p-3" role="alert">
                  {error}
                </p>
              )}

              <Button type="submit" className="w-full" disabled={loading} size="lg">
                {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                <Lock className="h-4 w-4 mr-2" aria-hidden />
                Create account
              </Button>
            </form>
          </CardContent>
        </Card>

        <div className="flex items-center justify-between text-sm">
          <Link href="/portal/login" className="inline-flex items-center gap-1.5 text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
            Already have an account? Sign in
          </Link>
          <Link href="/" className="text-xs text-muted-foreground hover:text-foreground">
            Back to home
          </Link>
        </div>
      </div>
    </div>
  );
}

/* ─── Helpers ──────────────────────────────────────────────────────────── */

function Section({
  title, icon: Icon, children,
}: { title: string; icon: React.ElementType; children: React.ReactNode }) {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <div className="h-7 w-7 rounded-full bg-blue-500/10 flex items-center justify-center">
          <Icon className="h-3.5 w-3.5 text-blue-600" aria-hidden />
        </div>
        <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
      </div>
      <div className="space-y-3 pl-9">{children}</div>
    </div>
  );
}

function Field({
  label, htmlFor, children, required, hint, icon: Icon,
}: {
  label: string;
  htmlFor: string;
  children: React.ReactNode;
  required?: boolean;
  hint?: string;
  icon?: React.ElementType;
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={htmlFor} className="text-xs font-medium flex items-center gap-1.5">
        {Icon && <Icon className="h-3 w-3 text-muted-foreground" aria-hidden />}
        {label}
        {required && <span className="text-destructive">*</span>}
      </label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function PasswordInput({
  id, value, onChange, placeholder, autoComplete,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  autoComplete?: string;
}) {
  return (
    <div className="relative">
      <Lock className={cn("absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground")} aria-hidden />
      <Input
        id={id}
        type="password"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        required
        autoComplete={autoComplete}
        className="pl-9"
      />
    </div>
  );
}
