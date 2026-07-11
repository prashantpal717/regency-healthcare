"use client";

/**
 * Patient forgot-password — 3-step self-service recovery.
 *
 * Step 1 ("mobile"):
 *   - Patient enters their registered mobile number.
 *   - We POST /api/auth/forgot-password/request, which always returns the
 *     same message whether or not the mobile is registered (so this screen
 *     can't be used to enumerate accounts) and sends an OTP if it is.
 * Step 2 ("otp"):
 *   - Patient enters the 4-digit OTP. We POST /api/auth/forgot-password/verify,
 *     which exchanges it for a single-use reset token (not a session).
 * Step 3 ("newPassword"):
 *   - Patient sets a new password. We POST /api/auth/forgot-password/reset
 *     with the reset token, then show a confirmation and link back to login.
 *
 * Rendered without the PatientShell — see `app/(portal)/layout.tsx`.
 */

import { useState } from "react";
import Link from "next/link";
import { Smartphone, Lock, KeyRound, Loader2, ArrowLeft, CheckCircle2 } from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { patientAuthApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";

type Step = "mobile" | "otp" | "newPassword" | "done";

export default function ForgotPasswordPage() {
  const { t } = useI18n();
  const fp = t.portal.forgotPassword;

  const [step, setStep] = useState<Step>("mobile");
  const [mobile, setMobile] = useState("");
  const [otp, setOtp] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleRequestOtp(e: React.FormEvent) {
    e.preventDefault();
    if (!/^[6-9]\d{9}$/.test(mobile)) {
      setError(fp.errors.invalidMobile);
      return;
    }
    setLoading(true);
    setError("");
    try {
      await patientAuthApi.requestPasswordReset(mobile);
      setStep("otp");
    } catch {
      // Request step never reveals whether the mobile is registered, so a
      // network/server error is the only failure mode worth surfacing.
      setError(fp.errors.resetFailed);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    if (otp.length !== 4) {
      setError(fp.errors.invalidOtp);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const { reset_token } = await patientAuthApi.verifyPasswordReset(mobile, otp);
      setResetToken(reset_token);
      setStep("newPassword");
    } catch {
      setError(fp.errors.otpFailed);
    } finally {
      setLoading(false);
    }
  }

  async function handleResendOtp() {
    setLoading(true);
    setError("");
    try {
      await patientAuthApi.requestPasswordReset(mobile);
    } catch {
      setError(fp.errors.resetFailed);
    } finally {
      setLoading(false);
    }
  }

  async function handleResetPassword(e: React.FormEvent) {
    e.preventDefault();
    if (newPassword.length < 4) {
      setError(fp.errors.passwordTooShort);
      return;
    }
    if (newPassword !== confirmPassword) {
      setError(fp.errors.passwordMismatch);
      return;
    }
    setLoading(true);
    setError("");
    try {
      await patientAuthApi.resetPassword(resetToken, newPassword);
      setStep("done");
    } catch {
      setError(fp.errors.resetFailed);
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
              {step === "done" ? fp.stepDone.title : fp.title}
            </CardTitle>
            <CardDescription>
              {step === "mobile" && fp.stepMobile.subtitle}
              {step === "otp" && fp.stepOtp.subtitle.replace("{{mobile}}", mobile)}
              {step === "newPassword" && fp.stepNewPassword.subtitle}
              {step === "done" && fp.stepDone.subtitle}
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {step === "mobile" && (
              <form onSubmit={handleRequestOtp} className="space-y-4">
                <div className="space-y-2">
                  <label htmlFor="mobile" className="text-sm font-medium">
                    {fp.stepMobile.mobileLabel}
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
                      maxLength={10}
                      value={mobile}
                      onChange={(e) => setMobile(e.target.value.replace(/\D/g, ""))}
                      placeholder={fp.stepMobile.mobilePlaceholder}
                      required
                      autoFocus
                      autoComplete="tel-national"
                    />
                  </div>
                </div>

                {error && (
                  <p className="text-sm text-destructive" role="alert">{error}</p>
                )}

                <Button type="submit" className="w-full" disabled={loading}>
                  {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                  {fp.stepMobile.sendOtp}
                </Button>
              </form>
            )}

            {step === "otp" && (
              <form onSubmit={handleVerifyOtp} className="space-y-4">
                <div className="space-y-2">
                  <label htmlFor="otp" className="text-sm font-medium">
                    {fp.stepOtp.otpLabel}
                  </label>
                  <Input
                    id="otp"
                    type="text"
                    inputMode="numeric"
                    maxLength={4}
                    value={otp}
                    onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
                    placeholder={fp.stepOtp.otpPlaceholder}
                    required
                    autoFocus
                    className="text-center text-2xl tracking-[0.5em] font-mono"
                    autoComplete="one-time-code"
                  />
                </div>

                {error && (
                  <p className="text-sm text-destructive" role="alert">{error}</p>
                )}

                <Button type="submit" className="w-full" disabled={loading}>
                  {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                  <KeyRound className="h-4 w-4 mr-2" aria-hidden />
                  {fp.stepOtp.verify}
                </Button>

                <div className="flex items-center justify-between text-sm">
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-foreground"
                    onClick={() => { setStep("mobile"); setOtp(""); setError(""); }}
                  >
                    ← {fp.backToLogin}
                  </button>
                  <button
                    type="button"
                    className="text-blue-600 hover:text-blue-700 disabled:opacity-50"
                    onClick={handleResendOtp}
                    disabled={loading}
                  >
                    {fp.stepOtp.resend}
                  </button>
                </div>
              </form>
            )}

            {step === "newPassword" && (
              <form onSubmit={handleResetPassword} className="space-y-4">
                <div className="space-y-2">
                  <label htmlFor="newPassword" className="text-sm font-medium">
                    {fp.stepNewPassword.newPasswordLabel}
                  </label>
                  <div className="relative">
                    <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                    <Input
                      id="newPassword"
                      type="password"
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      required
                      autoFocus
                      autoComplete="new-password"
                      className="pl-9"
                    />
                  </div>
                </div>
                <div className="space-y-2">
                  <label htmlFor="confirmPassword" className="text-sm font-medium">
                    {fp.stepNewPassword.confirmPasswordLabel}
                  </label>
                  <div className="relative">
                    <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                    <Input
                      id="confirmPassword"
                      type="password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      required
                      autoComplete="new-password"
                      className="pl-9"
                    />
                  </div>
                </div>

                {error && (
                  <p className="text-sm text-destructive" role="alert">{error}</p>
                )}

                <Button type="submit" className="w-full" disabled={loading}>
                  {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                  {fp.stepNewPassword.submit}
                </Button>
              </form>
            )}

            {step === "done" && (
              <div className="flex flex-col items-center gap-4 py-2 text-center">
                <CheckCircle2 className="h-10 w-10 text-emerald-500" aria-hidden />
                <Link
                  href="/portal/login"
                  className="inline-flex items-center gap-1.5 rounded-md border border-blue-500/30 bg-blue-500/5 px-4 py-2 text-sm font-semibold text-blue-700 hover:bg-blue-500/10 transition-colors"
                >
                  {fp.stepDone.backToLogin}
                </Link>
              </div>
            )}
          </CardContent>
        </Card>

        {step !== "done" && (
          <p className="text-center">
            <Link href="/portal/login" className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1">
              <ArrowLeft className="h-3 w-3" aria-hidden />
              {fp.backToLogin}
            </Link>
          </p>
        )}
      </div>
    </div>
  );
}
