"use client";

/**
 * Patient login screen — two-step flow.
 *
 * Step 1 ("password"):
 *   - Patient enters mobile + password.
 *   - We POST /api/auth/patient/login. On success the backend dispatches an
 *     OTP to the same mobile and returns {next_step: "otp"}.
 * Step 2 ("otp"):
 *   - Patient enters the 4-digit OTP printed in the backend console (dev) or
 *     received by SMS (prod). We POST /api/auth/otp/verify, which returns
 *     access + refresh tokens. We persist them via the Zustand store and
 *     redirect to /portal.
 *
 * The page is rendered WITHOUT the PatientShell — see the conditional in
 * `app/(portal)/layout.tsx`. New patients can jump to /portal/register from
 * the footer link.
 */

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { Smartphone, Lock, KeyRound, Loader2, Info, UserPlus, AlertCircle } from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { authApi, patientAuthApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";

type Step = "password" | "otp";

export default function PortalLoginPage() {
  const { t } = useI18n();
  const router = useRouter();
  const setAuth = useAppStore((s) => s.setAuth);

  // ``?reason=expired`` is appended by the api-client when an expired token
  // forces a sign-out (see ``_forceSignOut`` in lib/api.ts). Surfacing it
  // here lets the user know why they were redirected rather than landing
  // on a blank login screen with no context.
  const searchParams = useSearchParams();
  const expiredSession = searchParams?.get("reason") === "expired";

  const [step, setStep] = useState<Step>("password");
  const [mobile, setMobile] = useState("");
  const [password, setPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleVerifyPassword(e: React.FormEvent) {
    e.preventDefault();
    if (!/^[6-9]\d{9}$/.test(mobile)) {
      setError("Please enter a valid 10-digit mobile number starting with 6, 7, 8, or 9.");
      return;
    }
    if (password.length < 4) {
      setError("Please enter your password.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      await patientAuthApi.login(mobile, password);
      setStep("otp");
    } catch (err) {
      // Backend returns a single generic 401 message so we don't leak which
      // mobiles are registered.
      setError("Invalid mobile or password. If you don't have an account yet, create one below.");
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    if (otp.length !== 4) {
      setError("Please enter the 4-digit OTP.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const { access_token, refresh_token, patient_id } = await authApi.verifyOtp(mobile, otp);
      setAuth({
        token: access_token,
        refreshToken: refresh_token,
        mobile,
        patientId: patient_id ?? null,
        role: "patient",
      });
      router.replace("/portal");
    } catch {
      setError("Invalid OTP. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  async function handleResendOtp() {
    setLoading(true);
    setError("");
    try {
      await patientAuthApi.resendOtp(mobile);
    } catch {
      setError("Could not resend OTP. Please try again in a moment.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 py-12 bg-gradient-to-br from-blue-50/40 via-background to-background">
      <div className="w-full max-w-sm space-y-4">
        {/* Brand */}
        <div className="group flex flex-col items-center gap-2 mb-6">
          <LogoMark size="lg" />
          <LogoText size="xl" tagline={false} className="items-center" />
          <p className="text-[10px] tracking-[0.2em] uppercase text-muted-foreground">
            Patient Portal
          </p>
        </div>

        <Card>
          <CardHeader className="pb-4">
            <CardTitle className="text-lg">
              {step === "password" ? t.portal.login.title : "Verify OTP"}
            </CardTitle>
            <CardDescription>
              {step === "password"
                ? "Enter your mobile number and password to continue."
                : `We just sent a 4-digit code to +91 ${mobile}.`}
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {/* Expired-session banner — shown once when the api-client
                bounces the user here after a 401 + failed refresh. */}
            {expiredSession && step === "password" && (
              <div className="flex items-start gap-2 p-3 rounded-md border border-amber-300/60 bg-amber-50 dark:bg-amber-950/30 text-amber-900 dark:text-amber-200">
                <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden />
                <div className="text-xs leading-snug">
                  <p className="font-semibold">Your session expired</p>
                  <p className="opacity-90">
                    For your security, please sign in again to continue.
                  </p>
                </div>
              </div>
            )}
            {step === "password" ? (
              <form onSubmit={handleVerifyPassword} className="space-y-4">
                {/* Mobile */}
                <div className="space-y-2">
                  <label htmlFor="mobile" className="text-sm font-medium">
                    {t.portal.login.mobileLabel}
                  </label>
                  <div className="flex items-center gap-2">
                    <div className="flex items-center gap-1.5 h-10 px-3 rounded-md border bg-muted text-sm shrink-0">
                      <Smartphone className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                      <span>+91</span>
                    </div>
                    <Input
                      id="mobile"
                      type="tel"
                      inputMode="numeric"
                      pattern="\d{10}"
                      maxLength={10}
                      value={mobile}
                      onChange={(e) => setMobile(e.target.value.replace(/\D/g, ""))}
                      placeholder={t.portal.login.mobilePlaceholder}
                      required
                      autoFocus
                      autoComplete="tel-national"
                    />
                  </div>
                </div>

                {/* Password */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label htmlFor="password" className="text-sm font-medium">
                      Password
                    </label>
                    <Link
                      href="/portal/forgot-password"
                      className="text-xs text-blue-600 hover:text-blue-700"
                    >
                      Forgot password?
                    </Link>
                  </div>
                  <div className="relative">
                    <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                    <Input
                      id="password"
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter your password"
                      required
                      autoComplete="current-password"
                      className="pl-9"
                    />
                  </div>
                </div>

                {error && (
                  <p className="text-sm text-destructive" role="alert">
                    {error}
                  </p>
                )}

                <Button type="submit" className="w-full" disabled={loading}>
                  {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                  Continue
                </Button>
              </form>
            ) : (
              <form onSubmit={handleVerifyOtp} className="space-y-4">
                <div className="space-y-2">
                  <label htmlFor="otp" className="text-sm font-medium">
                    {t.portal.login.otpLabel}
                  </label>
                  <Input
                    id="otp"
                    type="text"
                    inputMode="numeric"
                    pattern="\d{4}"
                    maxLength={4}
                    value={otp}
                    onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
                    placeholder={t.portal.login.otpPlaceholder}
                    required
                    autoFocus
                    className="text-center text-2xl tracking-[0.5em] font-mono"
                    autoComplete="one-time-code"
                  />
                </div>

                {error && (
                  <p className="text-sm text-destructive" role="alert">
                    {error}
                  </p>
                )}

                <Button type="submit" className="w-full" disabled={loading}>
                  {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                  <KeyRound className="h-4 w-4 mr-2" aria-hidden />
                  {t.portal.login.verify}
                </Button>

                <div className="flex items-center justify-between text-sm">
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-foreground"
                    onClick={() => { setStep("password"); setOtp(""); setError(""); }}
                  >
                    ← Back
                  </button>
                  <button
                    type="button"
                    className="text-blue-600 hover:text-blue-700 disabled:opacity-50"
                    onClick={handleResendOtp}
                    disabled={loading}
                  >
                    Resend OTP
                  </button>
                </div>
              </form>
            )}

            {/* Dev hint — OTP is always 1234 in development. Gated to
                non-production builds only: showing default credentials in
                the UI is a real disclosure risk if this ever ships as-is
                (QA audit 2026-07). */}
            {process.env.NODE_ENV !== "production" && (
              <div className="flex items-start gap-2 rounded-md bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
                <Info className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden />
                <span>
                  Default password for seeded patients is <strong>1234</strong>.
                  In dev the OTP is always <strong>1234</strong> (also printed in the backend console).
                </span>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Register CTA */}
        <Card className="border-dashed">
          <CardContent className="py-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-sm font-medium">New to Regency Healthcare?</p>
                <p className="text-xs text-muted-foreground">
                  Create your patient account in under a minute.
                </p>
              </div>
              <Link
                href="/portal/register"
                className="inline-flex items-center gap-1.5 rounded-md border border-blue-500/30 bg-blue-500/5 px-3 py-1.5 text-sm font-semibold text-blue-700 hover:bg-blue-500/10 transition-colors shrink-0"
              >
                <UserPlus className="h-3.5 w-3.5" aria-hidden />
                Create account
              </Link>
            </div>
          </CardContent>
        </Card>

        <p className="text-center">
          <Link href="/" className="text-xs text-muted-foreground hover:text-foreground">
            ← Back to home
          </Link>
        </p>
      </div>
    </div>
  );
}
