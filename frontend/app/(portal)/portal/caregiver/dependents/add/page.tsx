"use client";

/**
 * Add Dependent — 4-step wizard.
 *
 * Steps
 * -----
 *   1. Relationship  — card grid (My child / Elderly parent / etc.)
 *   2. Details       — first/last name + DOB + gender + optional phone
 *   3. Consent       — request OTP to dependent's phone, verify it
 *   4. Done          — success state + "Open profile" CTA
 *
 * Animation language matches the patient-registration wizard so the
 * caregiver flow feels native (slide-in fade-in on Next).
 */

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft, ArrowRight, Loader2, Check, Baby, HeartPulse, Shield,
  Sparkles, ChevronRight, Smartphone, ScrollText, UserPlus,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { useQueryClient } from "@tanstack/react-query";
import {
  caregiverApi, type CaregiverRelationshipType,
  type AddDependentResponse, type ConsentOtpResponse,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";


type StepKey = "relationship" | "details" | "consent" | "done";
const STEPS: StepKey[] = ["relationship", "details", "consent", "done"];


// Cards shown on Step 1 — each maps to a relationship_type enum value.
const RELATIONSHIP_CARDS: { type: CaregiverRelationshipType; icon: React.ElementType }[] = [
  { type: "parent_of_minor",      icon: Baby       },
  { type: "guardian_of_minor",    icon: Shield     },
  { type: "adult_child_of_elder", icon: HeartPulse },
  { type: "legal_guardian",       icon: ScrollText },
  { type: "spouse_caregiver",     icon: UserPlus   },
];


export default function AddDependentPage() {
  const router = useRouter();
  const { t } = useI18n();
  const qc = useQueryClient();
  const setActiveDependent = useAppStore((s) => s.setActiveDependent);

  const [stepIdx, setStepIdx] = useState(0);
  const [direction, setDirection] = useState<"forward" | "back">("forward");

  // ── Wizard state ─────────────────────────────────────────────────
  const [relationshipType, setRelationshipType] = useState<CaregiverRelationshipType | null>(null);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dob, setDob] = useState("");
  const [gender, setGender] = useState<"male" | "female" | "other" | "">("");
  const [bloodGroup, setBloodGroup] = useState("");
  const [phone, setPhone] = useState("");

  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<AddDependentResponse | null>(null);

  const [otpInfo, setOtpInfo] = useState<ConsentOtpResponse | null>(null);
  const [otp, setOtp] = useState("");
  const [verifying, setVerifying] = useState(false);

  const stepKey = STEPS[stepIdx];
  const today = new Date().toISOString().split("T")[0];

  function goNext() { setError(""); setDirection("forward"); setStepIdx((i) => Math.min(i + 1, STEPS.length - 1)); }
  function goBack() { setError(""); setDirection("back");    setStepIdx((i) => Math.max(i - 1, 0)); }

  async function handleCreateRelationship() {
    if (!relationshipType) return;
    if (firstName.trim().length < 1 || lastName.trim().length < 1) {
      setError("Please enter their full name."); return;
    }
    if (!dob) { setError("Please enter their date of birth."); return; }
    if (!gender) { setError("Please pick their gender."); return; }
    setCreating(true); setError("");
    try {
      const res = await caregiverApi.addDependent({
        relationship_type: relationshipType,
        dependent: {
          first_name: firstName.trim(),
          last_name:  lastName.trim(),
          date_of_birth: dob,
          gender,
          blood_group: bloodGroup || null,
          dependent_phone: phone.trim() || null,
        },
      });
      setCreated(res);
      // If we have a phone, immediately request OTP and move to consent step.
      if (res.requires_otp) {
        const otpRes = await caregiverApi.requestConsentOtp(res.relationship_id);
        setOtpInfo(otpRes);
      }
      goNext();
    } catch (err: any) {
      setError(err?.message || "Could not create the relationship.");
    } finally {
      setCreating(false);
    }
  }

  async function handleVerifyOtp() {
    if (!created) return;
    if (otp.trim().length < 4) { setError("Enter the 6-digit code."); return; }
    setVerifying(true); setError("");
    try {
      await caregiverApi.verifyConsentOtp(created.relationship_id, otp.trim());
      qc.invalidateQueries({ queryKey: ["caregiver", "dependents"] });
      goNext();
    } catch (err: any) {
      setError(err?.message || "Could not verify the code.");
    } finally {
      setVerifying(false);
    }
  }

  const slideClass = direction === "forward"
    ? "motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-right-6 motion-safe:duration-350"
    : "motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-left-6  motion-safe:duration-350";

  const progress = useMemo(() => ((stepIdx + 1) / STEPS.length) * 100, [stepIdx]);

  return (
    <div className="max-w-xl mx-auto py-6 space-y-5">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{t.portal.caregiver.addWizard.title}</h1>
      </div>

      {/* Progress */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-muted-foreground">
            Step {stepIdx + 1} of {STEPS.length}
          </p>
          <div className="flex items-center gap-1">
            {STEPS.map((_, i) => (
              <span
                key={i}
                className={cn(
                  "h-1.5 rounded-full transition-all duration-500",
                  i < stepIdx
                    ? "w-2 bg-cyan-500"
                    : i === stepIdx
                      ? "w-6 bg-gradient-to-r from-cyan-500 to-violet-600"
                      : "w-2 bg-muted-foreground/25",
                )}
              />
            ))}
          </div>
        </div>
        <div className="h-1 w-full rounded-full bg-muted overflow-hidden">
          <div
            className="h-full rounded-full bg-gradient-to-r from-cyan-500 via-blue-500 to-violet-600 transition-all duration-700 ease-out"
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {/* Step body */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-lg">
            {t.portal.caregiver.addWizard.steps[stepKey].title}
          </CardTitle>
          {t.portal.caregiver.addWizard.steps[stepKey].subtitle && (
            <CardDescription>
              {t.portal.caregiver.addWizard.steps[stepKey].subtitle}
            </CardDescription>
          )}
        </CardHeader>

        <CardContent>
          <div key={stepIdx} className={cn("space-y-4", slideClass)}>
            {/* ── Step 1: Relationship ─────────────────────────────── */}
            {stepKey === "relationship" && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {RELATIONSHIP_CARDS.map(({ type, icon: Icon }) => {
                  const card = t.portal.caregiver.addWizard.relationshipCard[type];
                  const active = relationshipType === type;
                  return (
                    <button
                      key={type}
                      type="button"
                      onClick={() => setRelationshipType(type)}
                      className={cn(
                        "text-left p-3 rounded-xl border transition-all",
                        active
                          ? "border-cyan-500 bg-cyan-50/50 dark:bg-cyan-950/20 ring-2 ring-cyan-500/30 shadow-sm"
                          : "border-border hover:border-cyan-400 hover:bg-accent/40",
                      )}
                    >
                      <div className="flex items-center gap-2.5">
                        <div className={cn(
                          "h-9 w-9 rounded-lg flex items-center justify-center shrink-0",
                          active ? "bg-cyan-500/20 text-cyan-700" : "bg-muted text-muted-foreground",
                        )}>
                          <Icon className="h-4 w-4" aria-hidden />
                        </div>
                        <div className="min-w-0">
                          <p className="text-sm font-bold">{card.title}</p>
                          <p className="text-[10px] text-muted-foreground">{card.blurb}</p>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {/* ── Step 2: Details ──────────────────────────────────── */}
            {stepKey === "details" && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-3">
                  <Input placeholder={t.portal.caregiver.addWizard.firstName}
                    value={firstName} onChange={(e) => setFirstName(e.target.value)} maxLength={80} autoFocus />
                  <Input placeholder={t.portal.caregiver.addWizard.lastName}
                    value={lastName} onChange={(e) => setLastName(e.target.value)} maxLength={80} />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-[10px] text-muted-foreground font-semibold">
                      {t.portal.caregiver.addWizard.dob}
                    </label>
                    <Input type="date" max={today} value={dob} onChange={(e) => setDob(e.target.value)} className="mt-1" />
                  </div>
                  <div>
                    <label className="text-[10px] text-muted-foreground font-semibold">
                      {t.portal.caregiver.addWizard.gender}
                    </label>
                    <select
                      value={gender}
                      onChange={(e) => setGender(e.target.value as "male" | "female" | "other" | "")}
                      className="mt-1 h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    >
                      <option value="">Select…</option>
                      <option value="female">Female</option>
                      <option value="male">Male</option>
                      <option value="other">Other</option>
                    </select>
                  </div>
                </div>
                <div>
                  <label className="text-[10px] text-muted-foreground font-semibold">
                    {t.portal.caregiver.addWizard.bloodGroup}
                  </label>
                  <select
                    value={bloodGroup}
                    onChange={(e) => setBloodGroup(e.target.value)}
                    className="mt-1 h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                  >
                    <option value="">If you know…</option>
                    {["A+","A-","B+","B-","AB+","AB-","O+","O-"].map((b) => <option key={b}>{b}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-[10px] text-muted-foreground font-semibold">
                    {t.portal.caregiver.addWizard.dependentPhone}
                  </label>
                  <div className="relative mt-1">
                    <Smartphone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
                    <Input
                      type="tel" inputMode="numeric" maxLength={10}
                      placeholder="98XXXXXXXX"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value.replace(/\D/g, ""))}
                      className="pl-9"
                    />
                  </div>
                  <p className="text-[10px] text-muted-foreground mt-1">
                    {t.portal.caregiver.addWizard.dependentPhoneHint}
                  </p>
                </div>
              </div>
            )}

            {/* ── Step 3: Consent ──────────────────────────────────── */}
            {stepKey === "consent" && created && (
              <div className="space-y-4">
                <div className="rounded-lg border border-cyan-200/60 bg-cyan-50/50 dark:bg-cyan-950/20 p-3 text-[11px] leading-relaxed text-muted-foreground">
                  {t.portal.caregiver.consentNotice}
                </div>

                {created.requires_otp && otpInfo ? (
                  <>
                    <p className="text-xs text-muted-foreground">
                      {t.portal.caregiver.addWizard.otpHelp.replace(
                        "{{phone}}",
                        otpInfo.masked_phone || created.otp_target_phone || "their phone",
                      )}
                    </p>
                    {otpInfo.dev_otp && (
                      <div className="rounded-md border border-amber-300/60 bg-amber-50 text-amber-900 text-xs p-2">
                        <span className="font-semibold">{t.portal.caregiver.otpDevLabel}:</span>{" "}
                        <span className="font-mono tracking-wider">{otpInfo.dev_otp}</span>
                      </div>
                    )}
                    <Input
                      placeholder={t.portal.caregiver.addWizard.enterOtp}
                      value={otp}
                      onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
                      inputMode="numeric" maxLength={6}
                      className="font-mono text-center tracking-[0.4em] text-lg"
                    />
                    <Button
                      onClick={handleVerifyOtp}
                      disabled={otp.length < 4 || verifying}
                      className="w-full bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700"
                    >
                      {verifying
                        ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
                        : <Check className="h-4 w-4 mr-1.5" aria-hidden />}
                      {t.portal.caregiver.addWizard.verifyOtp}
                    </Button>
                  </>
                ) : (
                  <div className="rounded-lg border border-amber-200/60 bg-amber-50/50 dark:bg-amber-950/20 p-3 text-xs text-muted-foreground">
                    <p className="font-semibold text-amber-900 dark:text-amber-200 mb-1">
                      No mobile number provided
                    </p>
                    <p>
                      Without an OTP we can't confirm their consent right now. The
                      relationship is created in <strong>pending consent</strong>{" "}
                      status — a Regency admin will reach out for verbal verification
                      and activate access once confirmed.
                    </p>
                    <Button
                      variant="outline" size="sm"
                      className="mt-3"
                      onClick={() => goNext()}
                    >
                      I understand, continue
                    </Button>
                  </div>
                )}
              </div>
            )}

            {/* ── Step 4: Done ─────────────────────────────────────── */}
            {stepKey === "done" && created && (
              <div className="text-center py-4 space-y-2.5">
                <div className="h-14 w-14 rounded-full bg-emerald-500/15 ring-1 ring-emerald-500/30 mx-auto flex items-center justify-center">
                  <Check className="h-7 w-7 text-emerald-600" aria-hidden />
                </div>
                <p className="text-base font-bold">
                  {firstName} {lastName} is now on your care list.
                </p>
                <p className="text-xs text-muted-foreground">
                  {created.requires_otp
                    ? "Their consent is recorded. You can now manage their health from your account."
                    : "Awaiting admin verification — you'll get a notification when access is active."}
                </p>
                <div className="flex flex-wrap gap-2 justify-center pt-2">
                  <Button
                    onClick={() => {
                      setActiveDependent({ id: created.patient_id, name: `${firstName} ${lastName}` });
                      router.push(`/portal/caregiver/dependents/${created.patient_id}`);
                    }}
                    className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700"
                  >
                    {t.portal.caregiver.addWizard.doneCta}
                    <ChevronRight className="h-4 w-4 ml-1" aria-hidden />
                  </Button>
                  <Button variant="outline" onClick={() => window.location.reload()}>
                    {t.portal.caregiver.addWizard.addAnother}
                  </Button>
                </div>
              </div>
            )}

            {error && (
              <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
                {error}
              </div>
            )}

            {/* Action row */}
            {stepKey !== "done" && (
              <div className="flex items-center justify-between gap-2 pt-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={goBack}
                  disabled={stepIdx === 0 || creating || verifying}
                >
                  <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
                  Back
                </Button>
                {stepKey === "relationship" && (
                  <Button
                    onClick={goNext}
                    disabled={!relationshipType}
                    className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700"
                  >
                    Continue
                    <ArrowRight className="h-4 w-4 ml-1" aria-hidden />
                  </Button>
                )}
                {stepKey === "details" && (
                  <Button
                    onClick={handleCreateRelationship}
                    disabled={creating}
                    className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700"
                  >
                    {creating && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
                    {t.portal.caregiver.addWizard.sendOtp}
                    <ArrowRight className="h-4 w-4 ml-1" aria-hidden />
                  </Button>
                )}
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
