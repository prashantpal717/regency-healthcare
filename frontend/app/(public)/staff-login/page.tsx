"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Shield, Loader2, Eye, EyeOff, AlertCircle, ArrowRight,
  BarChart3, Stethoscope, Pill, MessageSquareWarning, HeartPulse, IndianRupee, Microscope, Users, Droplet,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import type { StaffRole } from "@/lib/store";
import { staffAuthApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { cn } from "@/lib/utils";

type PortalKey = "operations" | "pharmacy" | "grievance" | "doctor" | "nurse" | "hub" | "frontdesk" | "billing" | "lab" | "blood-bank" | "employee" | "analytics";

const PORTAL_ICON: Record<PortalKey, typeof Shield> = {
  operations: BarChart3,
  pharmacy: Pill,
  grievance: MessageSquareWarning,
  doctor: Stethoscope,
  nurse: HeartPulse,
  hub: Shield,
  frontdesk: Shield,
  billing: IndianRupee,
  lab: Microscope,
  "blood-bank": Droplet,
  employee: Users,
  analytics: BarChart3,
};

const PORTAL_ROLES: Record<PortalKey, StaffRole[]> = {
  operations: ["admin"],
  pharmacy:   ["pharmacist"],
  grievance:  ["admin"],
  doctor:     ["doctor"],
  nurse:      ["nurse"],
  hub:        ["admin", "doctor", "pharmacist", "nurse", "front_desk", "finance", "billing_exec", "cashier", "lab_technician", "pathologist", "blood_bank_technician", "blood_bank_officer", "employee", "hr_manager", "payroll_admin", "leadership_analytics"],
  frontdesk:  ["front_desk", "admin"],
  billing:    ["finance", "billing_exec", "cashier", "admin"],
  lab:        ["admin", "lab_technician", "pathologist"],
  "blood-bank": ["admin", "blood_bank_technician", "blood_bank_officer"],
  employee:   ["employee", "hr_manager", "payroll_admin", "admin"],
  analytics:  ["leadership_analytics", "admin"],
};

function inferPortalFromNext(next: string): PortalKey {
  if (next.startsWith("/operations"))      return "operations";
  if (next.startsWith("/pharmacy"))        return "pharmacy";
  if (next.startsWith("/admin/grievance")) return "grievance";
  if (next.startsWith("/grievance"))       return "grievance";
  if (next.startsWith("/doctor"))          return "doctor";
  if (next.startsWith("/nurse"))           return "nurse";
  if (next.startsWith("/frontdesk"))       return "frontdesk";
  if (next.startsWith("/billing"))         return "billing";
  if (next.startsWith("/blood-bank"))      return "blood-bank";
  if (next.startsWith("/lab"))             return "lab";
  if (next.startsWith("/employee"))        return "employee";
  if (next.startsWith("/analytics"))       return "analytics";
  return "hub";
}

function StaffLoginInner() {
  const { t, isHindi } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const setAuth = useAppStore((s) => s.setAuth);
  const role = useAppStore((s) => s.role);
  const token = useAppStore((s) => s.token);

  const next = params.get("next") || "/staff-portal";
  const portalParam = (params.get("portal") || inferPortalFromNext(next)) as PortalKey;
  const portal: PortalKey =
    (["operations", "pharmacy", "grievance", "doctor", "nurse", "hub", "frontdesk", "billing", "lab", "blood-bank", "employee", "analytics"] as PortalKey[]).includes(portalParam)
      ? portalParam
      : "hub";
  const reason = params.get("reason");

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // If already signed in WITH a permitted role, jump straight in.
  //
  // Skip this when we arrived via a guard bounce (`reason` set: expired/auth).
  // Otherwise a role that `PORTAL_ROLES` lets into a portal but the target
  // page's own guard rejects (e.g. billing_exec → /billing config) would
  // ping-pong login ⇄ page forever. With `reason` present we show the form
  // instead, so the worst case is "log in again", never an infinite blink.
  useEffect(() => {
    if (reason) return;
    const allowed = PORTAL_ROLES[portal];
    if (token && role && allowed.includes(role as StaffRole)) {
      router.replace(next);
    }
  }, [role, token, next, portal, router, reason]);

  const Icon = PORTAL_ICON[portal];
  const portalTitle    = t.staffLogin.portalTitles[portal];
  const portalSubtitle = t.staffLogin.portalSubtitles[portal];
  const rolesHint      = t.staffLogin.rolesNeeded[portal];

  const demoLines = useMemo(() => {
    const allowed = PORTAL_ROLES[portal];
    const out: string[] = [];
    if (allowed.includes("admin"))       out.push(t.staffLogin.demoAdmin);
    if (allowed.includes("doctor"))      out.push(t.staffLogin.demoDoctor);
    if (allowed.includes("pharmacist"))  out.push(t.staffLogin.demoPharmacist);
    if (allowed.includes("nurse"))       out.push(t.staffLogin.demoNurse);
    if (allowed.includes("front_desk"))  out.push(t.staffLogin.demoReception);
    if (allowed.includes("finance") || allowed.includes("billing_exec") || allowed.includes("cashier"))
      out.push(t.staffLogin.demoBilling);
    if (allowed.includes("lab_technician") || allowed.includes("pathologist"))
      out.push(t.staffLogin.demoLab);
    if (allowed.includes("blood_bank_technician") || allowed.includes("blood_bank_officer"))
      out.push(t.staffLogin.demoBloodBank);
    if (allowed.includes("employee") || allowed.includes("hr_manager") || allowed.includes("payroll_admin"))
      out.push(t.staffLogin.demoEmployee);
    if (allowed.includes("leadership_analytics"))
      out.push(t.staffLogin.demoAnalytics);
    return out;
  }, [portal, t]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError(t.staffLogin.invalid);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await staffAuthApi.login(username.trim(), password);
      const allowed = PORTAL_ROLES[portal];

      // Reject correct credentials with the wrong role for this portal.
      if (!allowed.includes(res.role as StaffRole)) {
        setError(t.staffLogin.wrongRole);
        setLoading(false);
        return;
      }

      setAuth({
        token: res.access_token,
        refreshToken: res.refresh_token,
        username: res.username,
        displayName: res.display_name,
        role: res.role,
        // Doctors carry their doctor_id in the JWT; surface it on the store
        // so doctor-portal pages can use it without decoding the token again.
        doctorId: res.doctor_id ?? null,
      });
      router.replace(next);
    } catch (err) {
      // Surface the backend's actual 401 detail when present (e.g. "Invalid
      // username or password") so the user understands the failure.
      const msg = err instanceof Error && err.message ? err.message : "";
      setError(msg && msg.length < 120 ? msg : t.staffLogin.invalid);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-[calc(100vh-12rem)] flex items-center justify-center px-4 py-10 sm:py-16 bg-gradient-to-br from-primary/5 via-background to-background">
      <div className="w-full max-w-md space-y-5">
        {/* Brand chip */}
        <div className="flex flex-col items-center gap-2 mb-2">
          <div className="h-14 w-14 rounded-2xl bg-primary/10 flex items-center justify-center ring-1 ring-primary/20">
            <Icon className="h-7 w-7 text-primary" aria-hidden />
          </div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary">
            {t.staffLogin.eyebrow}
          </p>
        </div>

        <Card className="border-primary/10 shadow-lg">
          <CardHeader className="pb-4">
            <CardTitle className={cn("text-xl", isHindi && "font-hindi")}>
              {portalTitle}
            </CardTitle>
            <CardDescription className={cn(isHindi && "font-hindi")}>
              {portalSubtitle}
            </CardDescription>
            <p className="text-[11px] text-muted-foreground mt-1.5 font-medium">
              · {rolesHint} ·
            </p>
          </CardHeader>

          <CardContent className="space-y-4">
            {reason && !error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800"
              >
                <AlertCircle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden />
                <span>
                  {reason === "expired"
                    ? t.staffLogin.sessionExpired
                    : t.staffLogin.requiresSignIn}
                </span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <label htmlFor="staff-username" className="text-sm font-medium">
                  {t.staffLogin.usernameLabel}
                </label>
                <Input
                  id="staff-username"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder={t.staffLogin.usernamePlaceholder}
                  required
                  autoFocus
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="staff-password" className="text-sm font-medium">
                  {t.staffLogin.passwordLabel}
                </label>
                <div className="relative">
                  <Input
                    id="staff-password"
                    type={showPwd ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={t.staffLogin.passwordPlaceholder}
                    required
                    className="pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd((v) => !v)}
                    aria-label={showPwd ? "Hide password" : "Show password"}
                    className="absolute right-2 top-1/2 -translate-y-1/2 h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted"
                  >
                    {showPwd ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
                  </button>
                </div>
              </div>

              {error && (
                <p className="text-sm text-destructive flex items-center gap-1.5" role="alert">
                  <AlertCircle className="h-3.5 w-3.5" aria-hidden />
                  {error}
                </p>
              )}

              <Button type="submit" className="w-full" disabled={loading}>
                {loading ? (
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
                ) : (
                  <ArrowRight className="h-4 w-4 mr-2" aria-hidden />
                )}
                {t.staffLogin.submit}
              </Button>
            </form>

            <p className="text-[11px] text-muted-foreground leading-relaxed border-t pt-3">
              {t.staffLogin.notice}
            </p>

            {demoLines.length > 0 && (
              <div className="rounded-md bg-muted/40 border p-3 text-xs space-y-1">
                <p className="font-semibold mb-1">{t.staffLogin.demoTitle}</p>
                {demoLines.map((line) => (
                  <p key={line} className="font-mono text-muted-foreground">{line}</p>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <div className="text-center">
          <Link href="/home" className="text-sm text-muted-foreground hover:text-foreground">
            {t.staffLogin.backToHome}
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function StaffLoginPage() {
  return (
    <Suspense fallback={null}>
      <StaffLoginInner />
    </Suspense>
  );
}
