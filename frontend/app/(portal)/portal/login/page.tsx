"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Heart, Smartphone, KeyRound, Loader2, Info } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { authApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";

export default function PortalLoginPage() {
  const { t } = useI18n();
  const router = useRouter();
  const setAuth = useAppStore((s) => s.setAuth);

  const [step, setStep] = useState<"mobile" | "otp">("mobile");
  const [mobile, setMobile] = useState("");
  const [otp, setOtp] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSendOtp(e: React.FormEvent) {
    e.preventDefault();
    if (!/^\d{10}$/.test(mobile)) {
      setError("Please enter a valid 10-digit mobile number.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      await authApi.sendOtp(mobile);
      setStep("otp");
    } catch {
      setError(t.errors.network);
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
      const { access_token } = await authApi.verifyOtp(mobile, otp);
      // Decode patient_id from JWT payload (base64 middle segment)
      let patientId: string | null = null;
      try {
        const payload = JSON.parse(atob(access_token.split(".")[1]));
        patientId = payload.patient_id ?? null;
      } catch {}
      setAuth({
        token: access_token,
        mobile,
        patientId,
        role: "patient",
      });
      router.replace("/portal");
    } catch {
      setError("Invalid OTP. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-[calc(100vh-12rem)] flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm space-y-4">
        {/* Logo */}
        <div className="flex flex-col items-center gap-2 mb-6">
          <div className="h-12 w-12 rounded-full bg-primary/10 flex items-center justify-center">
            <Heart className="h-6 w-6 text-primary fill-primary" aria-hidden />
          </div>
          <h1 className="text-xl font-bold">{t.common.appName}</h1>
        </div>

        <Card>
          <CardHeader className="pb-4">
            <CardTitle className="text-lg">{t.portal.login.title}</CardTitle>
            <CardDescription>
              {step === "mobile"
                ? t.portal.login.subtitle
                : t.portal.login.otpSent}
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {step === "mobile" ? (
              <form onSubmit={handleSendOtp} className="space-y-4">
                <div className="space-y-2">
                  <label
                    htmlFor="mobile"
                    className="text-sm font-medium"
                  >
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

                {error && (
                  <p className="text-sm text-destructive" role="alert">
                    {error}
                  </p>
                )}

                <Button type="submit" className="w-full" disabled={loading}>
                  {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                  {t.portal.login.sendOtp}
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

                <button
                  type="button"
                  className="text-sm text-muted-foreground hover:text-foreground w-full text-center"
                  onClick={() => { setStep("mobile"); setOtp(""); setError(""); }}
                >
                  ← Change number
                </button>
              </form>
            )}

            {/* Dev note */}
            <div className="flex items-start gap-2 rounded-md bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
              <Info className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden />
              <span>{t.portal.login.devNote}</span>
            </div>

            {/* Demo numbers */}
            <p className="text-xs text-muted-foreground text-center">
              Demo patients: 9876543210 – 9876543214
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
