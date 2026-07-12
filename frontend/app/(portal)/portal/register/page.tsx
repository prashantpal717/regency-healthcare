"use client";

/**
 * Patient registration — 5-step wizard.
 *
 * Why a wizard (not a single long form)?
 *   The original page asked for ~20 fields at once and was visually
 *   exhausting on a phone. Splitting the journey into bite-sized steps
 *   reduces perceived effort, gives the patient clear progress, and lets
 *   us validate each step's invariants before the next paint.
 *
 * Step plan
 * ---------
 *   1. Account     — mobile + password (required to create the user row)
 *   2. Identity    — name + DOB + gender (lets the dashboard greet them)
 *   3. Address     — Indian postal address with cascading State→District
 *   4. Medical     — blood group + conditions + allergies + emergency
 *                    contact (all optional, big "Skip" CTA)
 *   5. Consent     — DPDP Act 2023 checkboxes; data_processing required
 *
 * Animation choices
 * -----------------
 * Per-step transition uses Tailwind's ``animate-in fade-in
 * slide-in-from-right-4`` (350ms cubic-bezier) so the form glides rather
 * than jumps. The progress bar tween is CSS `width transition`. Buttons
 * use hover/active scale + shadow for tactility. All motion respects
 * `prefers-reduced-motion` via the global `motion-safe:` prefix.
 */

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  Smartphone, Lock, User, Calendar, Droplets, Mail, HeartPulse,
  AlertTriangle, Phone, Loader2, ArrowLeft, ArrowRight, Check,
  Home, MapPin, Shield, Sparkles, ChevronRight,
} from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { patientAuthApi, type PatientRegisterRequest } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { INDIAN_STATES, getDistricts } from "@/lib/data/india-geo";
import { cn } from "@/lib/utils";


type Gender = "male" | "female" | "other";

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] as const;


// ── Form state ────────────────────────────────────────────────────────────
interface FormState {
  mobile: string;
  password: string;
  confirmPassword: string;
  fullName: string;
  dateOfBirth: string;
  gender: Gender | "";
  bloodGroup: string;
  email: string;
  conditions: string;
  allergies: string;
  emergencyName: string;
  emergencyRelation: string;
  emergencyPhone: string;
  addressLine1: string;
  addressLine2: string;
  landmark: string;
  city: string;
  district: string;
  state: string;
  country: string;
  pincode: string;
  consentDataProcessing: boolean;
  consentMarketing: boolean;
  consentAbdm: boolean;
}

const EMPTY: FormState = {
  mobile: "", password: "", confirmPassword: "", fullName: "",
  dateOfBirth: "", gender: "", bloodGroup: "", email: "",
  conditions: "", allergies: "",
  emergencyName: "", emergencyRelation: "", emergencyPhone: "",
  addressLine1: "", addressLine2: "", landmark: "",
  city: "", district: "", state: "", country: "India", pincode: "",
  consentDataProcessing: false, consentMarketing: false, consentAbdm: false,
};

function splitCSV(raw: string): string[] {
  return raw.split(",").map((s) => s.trim()).filter(Boolean);
}

function calcAge(isoDate: string): number {
  const dob = new Date(isoDate);
  const today = new Date();
  let age = today.getFullYear() - dob.getFullYear();
  const hasHadBirthdayThisYear =
    today.getMonth() > dob.getMonth() ||
    (today.getMonth() === dob.getMonth() && today.getDate() >= dob.getDate());
  if (!hasHadBirthdayThisYear) age -= 1;
  return age;
}


// ── Step definitions ──────────────────────────────────────────────────────
//
// Kept as a const-tuple so per-step metadata (icon, title key, validator)
// stays colocated and the index narrows correctly through the array.
const STEPS = ["account", "identity", "address", "medical", "consent"] as const;
type StepKey = typeof STEPS[number];

// Narrow titleKey to only those entries on `t.portal.wizard` that are
// `{title,subtitle}` objects (filters out the string entries like
// `back` / `next` / `finish`). Avoids a TS narrowing failure when we
// access ``t.portal.wizard[titleKey].title``.
type StepTitleKey =
  | "stepAccount" | "stepIdentity" | "stepAddress"
  | "stepMedical" | "stepConsent";

interface StepMeta {
  icon: React.ElementType;
  titleKey: StepTitleKey;
}
const STEP_META: Record<StepKey, StepMeta> = {
  account:  { icon: Smartphone, titleKey: "stepAccount"  },
  identity: { icon: User,       titleKey: "stepIdentity" },
  address:  { icon: Home,       titleKey: "stepAddress"  },
  medical:  { icon: HeartPulse, titleKey: "stepMedical"  },
  consent:  { icon: Shield,     titleKey: "stepConsent"  },
};


// ── Page component ────────────────────────────────────────────────────────
export default function PatientRegisterPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { t } = useI18n();
  const setAuth = useAppStore((s) => s.setAuth);

  const [stepIdx, setStepIdx] = useState(0);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // `direction` controls which side the next step slides in from — so
  // pressing Back also looks natural (slides from the left).
  const [direction, setDirection] = useState<"forward" | "back">("forward");

  const stepKey = STEPS[stepIdx];
  const StepIcon = STEP_META[stepKey].icon;
  const titleKey = STEP_META[stepKey].titleKey;

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  /**
   * Per-step validation. Returns an error string when the step can't
   * advance, or null on success. Kept outside the JSX so the same rules
   * cover both the Next button click and a future "submit on Enter"
   * keyboard handler.
   */
  function validateStep(idx: number): string | null {
    const s = STEPS[idx];
    if (s === "account") {
      if (!/^[6-9]\d{9}$/.test(form.mobile)) {
        return "Enter a valid 10-digit mobile number starting with 6, 7, 8, or 9.";
      }
      if (form.password.length < 8) return "Password must be at least 8 characters.";
      if (!/[A-Za-z]/.test(form.password)) return "Password must contain at least one letter.";
      if (!/\d/.test(form.password)) return "Password must contain at least one digit.";
      if (form.password !== form.confirmPassword) return "Passwords don't match — re-enter to confirm.";
    }
    if (s === "identity") {
      if (!/^[A-Za-z][A-Za-z .'-]{1,119}$/.test(form.fullName.trim())) {
        return "Name must contain only letters, spaces, and . ' - characters.";
      }
      if (!form.dateOfBirth) return "Please enter your date of birth.";
      if (calcAge(form.dateOfBirth) < 18) {
        return "You must be 18 or older to create your own account. To manage care for someone younger, add them as a dependent after signing up.";
      }
      // Email is optional (backend: `Optional[EmailStr]`) — only validate
      // format when the patient actually typed something.
      if (form.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
        return "Enter a valid email address.";
      }
    }
    if (s === "address") {
      if (form.pincode && !/^\d{6}$/.test(form.pincode)) return t.portal.address.invalidPincode;
    }
    if (s === "medical") {
      if (form.emergencyPhone && !/^[6-9]\d{9}$/.test(form.emergencyPhone)) {
        return "Emergency contact phone must be a valid 10-digit mobile number starting with 6, 7, 8, or 9.";
      }
      if (form.emergencyName && !/^[A-Za-z][A-Za-z .'-]{1,119}$/.test(form.emergencyName.trim())) {
        return "Emergency contact name must contain only letters, spaces, and . ' - characters.";
      }
    }
    if (s === "consent") {
      if (!form.consentDataProcessing) return t.portal.consent.mustAgree;
    }
    return null;
  }

  function goNext() {
    const err = validateStep(stepIdx);
    if (err) { setError(err); return; }
    setError("");
    if (stepIdx < STEPS.length - 1) {
      setDirection("forward");
      setStepIdx(stepIdx + 1);
    } else {
      void handleSubmit();
    }
  }

  function goBack() {
    if (stepIdx === 0) return;
    setError("");
    setDirection("back");
    setStepIdx(stepIdx - 1);
  }

  function skipStep() {
    // Skip is only offered on the medical step. Just advance — nothing
    // to validate because every field is optional.
    setError("");
    setDirection("forward");
    setStepIdx(stepIdx + 1);
  }

  async function handleSubmit() {
    setLoading(true);
    setError("");

    const body: PatientRegisterRequest = {
      mobile: form.mobile,
      password: form.password,
      full_name: form.fullName.trim(),
      date_of_birth: form.dateOfBirth,
      gender: (form.gender || null) as Gender | null,
      blood_group: form.bloodGroup || null,
      email: form.email || null,
      conditions: splitCSV(form.conditions),
      allergies: splitCSV(form.allergies),
      emergency_contact: (form.emergencyName || form.emergencyPhone)
        ? { name: form.emergencyName || undefined,
            relation: form.emergencyRelation || undefined,
            phone: form.emergencyPhone || undefined }
        : null,
      address_line1: form.addressLine1.trim() || null,
      address_line2: form.addressLine2.trim() || null,
      landmark:      form.landmark.trim()      || null,
      city:          form.city.trim()          || null,
      district:      form.district.trim()      || null,
      state:         form.state.trim()         || null,
      country:       form.country.trim()       || "India",
      pincode:       form.pincode.trim()       || null,
      consent_data_processing: form.consentDataProcessing,
      consent_marketing:       form.consentMarketing,
      consent_abdm_sharing:    form.consentAbdm,
    };

    try {
      const { access_token, refresh_token, patient_id } = await patientAuthApi.register(body);
      setAuth({
        token: access_token, refreshToken: refresh_token,
        mobile: form.mobile, patientId: patient_id ?? null,
        role: "patient", displayName: form.fullName.trim(),
      });
      // New identity on this device — drop any queries cached under a
      // previous account (same rationale as the login page).
      queryClient.clear();
      router.replace("/portal");
    } catch (err: any) {
      const msg = typeof err?.message === "string" ? err.message : "Registration failed.";
      if (msg.includes("already exists") || msg.includes("409")) {
        setError("This mobile number is already registered. Try logging in instead.");
      } else if (msg.includes("Data processing")) {
        setError(t.portal.consent.mustAgree);
        setStepIdx(STEPS.indexOf("consent"));
      } else {
        setError("Could not create your account. Please check your details and try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  // Slide direction class — used by the wrapper that contains the step body.
  const slideClass = direction === "forward"
    ? "motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-right-6 motion-safe:duration-350"
    : "motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-left-6 motion-safe:duration-350";

  const progressPct = useMemo(() => ((stepIdx + 1) / STEPS.length) * 100, [stepIdx]);

  return (
    <div className="min-h-screen px-4 py-8 sm:py-12 bg-gradient-to-br from-cyan-50/40 via-background to-violet-50/40 dark:from-cyan-950/20 dark:to-violet-950/20">
      <div className="max-w-md mx-auto">
        {/* Brand */}
        <div className="flex flex-col items-center gap-1.5 mb-5">
          <LogoMark size="md" animate={false} />
          <LogoText size="lg" tagline={false} className="items-center" />
          <p className="text-[10px] tracking-[0.2em] uppercase text-muted-foreground">
            Patient Portal
          </p>
        </div>

        {/* ── Progress indicator ──────────────────────────────────────── */}
        <div className="mb-4">
          <div className="flex items-center justify-between mb-2">
            <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-muted-foreground">
              {t.portal.wizard.stepOf
                .replace("{{n}}", String(stepIdx + 1))
                .replace("{{total}}", String(STEPS.length))}
            </p>
            <div className="flex items-center gap-1">
              {STEPS.map((_, i) => (
                <span
                  key={i}
                  className={cn(
                    "h-1.5 rounded-full transition-all duration-500",
                    i < stepIdx
                      ? "w-2 bg-cyan-500"        // completed: small filled dot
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
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>

        {/* ── Step card ───────────────────────────────────────────────── */}
        <Card className="relative overflow-hidden">
          {/* Decorative gradient corner — same vocabulary as the rest of the brand */}
          <div
            aria-hidden
            className="absolute -top-12 -right-12 h-32 w-32 rounded-full bg-cyan-400/15 blur-3xl motion-safe:animate-blob pointer-events-none"
          />

          <CardHeader className="pb-3 relative">
            <div className="flex items-start gap-3">
              <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-cyan-500/15 to-violet-500/15 ring-1 ring-cyan-500/25 flex items-center justify-center shrink-0">
                <StepIcon className="h-5 w-5 text-cyan-700" aria-hidden />
              </div>
              <div className="min-w-0 flex-1">
                <CardTitle className="text-lg leading-tight">
                  {t.portal.wizard[titleKey].title}
                </CardTitle>
                <CardDescription className="text-xs mt-1">
                  {t.portal.wizard[titleKey].subtitle}
                </CardDescription>
              </div>
            </div>
          </CardHeader>

          <CardContent className="relative">
            {/* Step body — re-mounts on stepIdx change via the React `key`
                so the animation classes re-fire on every transition. */}
            <div
              key={stepIdx}
              className={cn("space-y-4", slideClass)}
              onKeyDown={(e) => {
                // Press Enter to advance (unless inside a textarea).
                if (e.key === "Enter" && (e.target as HTMLElement).tagName !== "TEXTAREA") {
                  e.preventDefault();
                  goNext();
                }
              }}
            >
              {stepKey === "account"  && <StepAccount  form={form} update={update} />}
              {stepKey === "identity" && <StepIdentity form={form} update={update} />}
              {stepKey === "address"  && <StepAddress  form={form} update={update} />}
              {stepKey === "medical"  && <StepMedical  form={form} update={update} />}
              {stepKey === "consent"  && <StepConsent  form={form} update={update} />}

              {error && (
                <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive animate-in fade-in slide-in-from-top-1 duration-200">
                  {error}
                </div>
              )}

              {/* Action row */}
              <div className="flex items-center justify-between gap-2 pt-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={goBack}
                  disabled={stepIdx === 0 || loading}
                  className="text-muted-foreground"
                >
                  <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
                  {t.portal.wizard.back}
                </Button>

                <div className="flex items-center gap-1.5">
                  {/* Skip only on the medical step. */}
                  {stepKey === "medical" && (
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={skipStep}
                      disabled={loading}
                      className="text-muted-foreground text-xs"
                    >
                      {t.portal.wizard.skip}
                    </Button>
                  )}
                  <Button
                    type="button"
                    onClick={goNext}
                    disabled={loading || (stepKey === "consent" && !form.consentDataProcessing)}
                    size="lg"
                    className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 shadow-lg shadow-cyan-500/25 transition-transform hover:scale-[1.02] active:scale-95"
                  >
                    {loading ? (
                      <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
                    ) : stepKey === "consent" ? (
                      <Check className="h-4 w-4 mr-1.5" aria-hidden />
                    ) : (
                      <ArrowRight className="h-4 w-4 ml-1 order-2" aria-hidden />
                    )}
                    <span className="order-1">
                      {stepKey === "consent" ? t.portal.wizard.finish : t.portal.wizard.next}
                    </span>
                  </Button>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <div className="mt-4 flex items-center justify-center text-xs text-muted-foreground">
          <Link href="/portal/login" className="inline-flex items-center gap-1 hover:text-foreground">
            <ArrowLeft className="h-3 w-3" aria-hidden />
            Already have an account? Sign in
          </Link>
        </div>
      </div>
    </div>
  );
}


// ──────────────────────────────────────────────────────────────────────────
//  Step components — each takes the shared form state + updater.
//  Keeping them in this file (not separate files) because they share a
//  TINY surface area (one prop interface, no logic) and the locality
//  makes the wizard easier to read top-to-bottom.
// ──────────────────────────────────────────────────────────────────────────

interface StepProps {
  form: FormState;
  update: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
}

function FieldLabel({ children, htmlFor, hint }: {
  children: React.ReactNode; htmlFor: string; hint?: string;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={htmlFor} className="text-xs font-semibold text-foreground">
        {children}
      </label>
      {hint && <p className="text-[10px] text-muted-foreground">{hint}</p>}
    </div>
  );
}


// ── Step 1: Account ──────────────────────────────────────────────────────
function StepAccount({ form, update }: StepProps) {
  const { t } = useI18n();
  return (
    <div className="space-y-3">
      <div>
        <FieldLabel htmlFor="mobile">Mobile number</FieldLabel>
        <div className="relative mt-1">
          <Smartphone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            id="mobile"
            type="tel"
            inputMode="numeric"
            maxLength={10}
            placeholder="10-digit number"
            value={form.mobile}
            onChange={(e) => update("mobile", e.target.value.replace(/\D/g, ""))}
            className="pl-9"
            autoFocus
          />
        </div>
      </div>
      <div>
        <FieldLabel htmlFor="password" hint="At least 8 characters, with a letter and a number">Create password</FieldLabel>
        <PasswordInput
          id="password"
          icon={Lock}
          value={form.password}
          onChange={(e) => update("password", e.target.value)}
          placeholder="••••"
          className="mt-1"
          showLabel={t.a11y.showPassword}
          hideLabel={t.a11y.hidePassword}
        />
      </div>
      <div>
        <FieldLabel htmlFor="confirmPassword">Confirm password</FieldLabel>
        <PasswordInput
          id="confirmPassword"
          icon={Lock}
          value={form.confirmPassword}
          onChange={(e) => update("confirmPassword", e.target.value)}
          placeholder="••••"
          className="mt-1"
          showLabel={t.a11y.showPassword}
          hideLabel={t.a11y.hidePassword}
        />
      </div>
    </div>
  );
}


// ── Step 2: Identity ─────────────────────────────────────────────────────
function StepIdentity({ form, update }: StepProps) {
  const today = new Date().toISOString().split("T")[0];
  return (
    <div className="space-y-3">
      <div>
        <FieldLabel htmlFor="fullName">Full name</FieldLabel>
        <div className="relative mt-1">
          <User className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            id="fullName" placeholder="As on your ID"
            value={form.fullName}
            onChange={(e) => update("fullName", e.target.value)}
            className="pl-9" autoFocus
          />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <FieldLabel htmlFor="dob" hint="You must be 18+ to sign up">Date of birth</FieldLabel>
          <div className="relative mt-1">
            <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
            <Input
              id="dob" type="date" max={today}
              value={form.dateOfBirth}
              onChange={(e) => update("dateOfBirth", e.target.value)}
              className="pl-9"
              required
            />
          </div>
        </div>
        <div>
          <FieldLabel htmlFor="gender">Gender</FieldLabel>
          <select
            id="gender"
            value={form.gender}
            onChange={(e) => update("gender", e.target.value as Gender | "")}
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
        <FieldLabel htmlFor="email" hint="Optional — for receipts and lab alerts">Email</FieldLabel>
        <div className="relative mt-1">
          <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            id="email" type="email"
            value={form.email}
            onChange={(e) => update("email", e.target.value)}
            className="pl-9" placeholder="you@example.com"
          />
        </div>
      </div>
    </div>
  );
}


// ── Step 3: Address ──────────────────────────────────────────────────────
function StepAddress({ form, update }: StepProps) {
  const { t } = useI18n();
  const districts = getDistricts(form.state);
  // When the patient changes state, clear the district so a stale value
  // from the previous state doesn't get submitted.
  function setState(newState: string) {
    update("state", newState);
    if (getDistricts(newState) === null) {
      // free-text input on next render — keep whatever they typed
    } else if (form.district && !(getDistricts(newState) ?? []).includes(form.district)) {
      update("district", "");
    }
  }

  return (
    <div className="space-y-3">
      <p className="text-[11px] text-muted-foreground -mt-1">
        {t.portal.address.sectionHint}
      </p>
      <Input
        placeholder={t.portal.address.line1}
        value={form.addressLine1}
        onChange={(e) => update("addressLine1", e.target.value)}
        maxLength={200} autoFocus
      />
      <Input
        placeholder={t.portal.address.line2}
        value={form.addressLine2}
        onChange={(e) => update("addressLine2", e.target.value)}
        maxLength={200}
      />
      <Input
        placeholder={t.portal.address.landmark}
        value={form.landmark}
        onChange={(e) => update("landmark", e.target.value)}
        maxLength={200}
      />
      <div className="grid grid-cols-2 gap-3">
        <select
          value={form.state}
          onChange={(e) => setState(e.target.value)}
          className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
          aria-label={t.portal.address.state}
        >
          <option value="">{t.portal.address.selectState}</option>
          {INDIAN_STATES.map((s) => (
            <option key={s.code} value={s.name}>{s.name}</option>
          ))}
        </select>
        {/* District: dropdown when the state has a curated list,
            free-text input otherwise. */}
        {districts ? (
          <select
            value={form.district}
            onChange={(e) => update("district", e.target.value)}
            className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
            aria-label={t.portal.address.district}
          >
            <option value="">{t.portal.address.selectDistrict}</option>
            {districts.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        ) : (
          <Input
            placeholder={t.portal.address.district}
            value={form.district}
            onChange={(e) => update("district", e.target.value)}
            maxLength={100}
          />
        )}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Input
          placeholder={t.portal.address.city}
          value={form.city}
          onChange={(e) => update("city", e.target.value)}
          maxLength={100}
        />
        <Input
          placeholder={t.portal.address.pincode}
          value={form.pincode}
          onChange={(e) => update("pincode", e.target.value.replace(/\D/g, ""))}
          inputMode="numeric" maxLength={6}
        />
      </div>
    </div>
  );
}


// ── Step 4: Medical (all optional) ───────────────────────────────────────
function StepMedical({ form, update }: StepProps) {
  return (
    <div className="space-y-3">
      <div>
        <FieldLabel htmlFor="bg">Blood group</FieldLabel>
        <select
          id="bg"
          value={form.bloodGroup}
          onChange={(e) => update("bloodGroup", e.target.value)}
          className="mt-1 h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
        >
          <option value="">Select if you know…</option>
          {BLOOD_GROUPS.map((b) => <option key={b} value={b}>{b}</option>)}
        </select>
      </div>
      <div>
        <FieldLabel htmlFor="conditions" hint="Comma-separated. e.g. Hypertension, Type 2 Diabetes">
          Chronic conditions
        </FieldLabel>
        <div className="relative mt-1">
          <HeartPulse className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            id="conditions" value={form.conditions}
            onChange={(e) => update("conditions", e.target.value)}
            className="pl-9"
          />
        </div>
      </div>
      <div>
        <FieldLabel htmlFor="allergies" hint="Comma-separated. e.g. Penicillin, Peanuts">Allergies</FieldLabel>
        <div className="relative mt-1">
          <AlertTriangle className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            id="allergies" value={form.allergies}
            onChange={(e) => update("allergies", e.target.value)}
            className="pl-9"
          />
        </div>
      </div>
      <fieldset className="rounded-md border p-3">
        <legend className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground px-1">
          Emergency contact (optional)
        </legend>
        <div className="grid grid-cols-3 gap-2 mt-1">
          <Input placeholder="Name" value={form.emergencyName} onChange={(e) => update("emergencyName", e.target.value)} />
          <Input placeholder="Relation" value={form.emergencyRelation} onChange={(e) => update("emergencyRelation", e.target.value)} />
          <Input placeholder="Phone" type="tel" inputMode="numeric" maxLength={10}
            value={form.emergencyPhone}
            onChange={(e) => update("emergencyPhone", e.target.value.replace(/\D/g, ""))}
          />
        </div>
      </fieldset>
    </div>
  );
}


// ── Step 5: Consent ──────────────────────────────────────────────────────
function StepConsent({ form, update }: StepProps) {
  const { t } = useI18n();
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-cyan-200/60 bg-cyan-50/50 dark:bg-cyan-950/20 p-3 text-[11px] leading-relaxed text-muted-foreground">
        {t.portal.consent.intro}
      </div>

      <ConsentBox
        required
        checked={form.consentDataProcessing}
        onChange={(v) => update("consentDataProcessing", v)}
        title={t.portal.consent.dataProcessing.title}
        detail={t.portal.consent.dataProcessing.detail}
      />
      <ConsentBox
        checked={form.consentMarketing}
        onChange={(v) => update("consentMarketing", v)}
        title={t.portal.consent.marketing.title}
        detail={t.portal.consent.marketing.detail}
      />
      <ConsentBox
        checked={form.consentAbdm}
        onChange={(v) => update("consentAbdm", v)}
        title={t.portal.consent.abdm.title}
        detail={t.portal.consent.abdm.detail}
      />

      <p className="text-[10px] text-muted-foreground italic">
        {t.portal.consent.yourRights}
      </p>
    </div>
  );
}


function ConsentBox({ checked, onChange, title, detail, required }: {
  checked: boolean;
  onChange: (v: boolean) => void;
  title: string;
  detail: string;
  required?: boolean;
}) {
  return (
    <label
      className={cn(
        "flex items-start gap-2.5 rounded-lg border p-3 cursor-pointer transition-all duration-200",
        checked
          ? "border-cyan-400 bg-cyan-50/50 dark:bg-cyan-950/20 shadow-sm"
          : "border-border hover:bg-accent/30",
      )}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-4 w-4 shrink-0 rounded border-input text-cyan-600 focus:ring-cyan-500"
        required={required}
      />
      <div className="min-w-0">
        <p className="text-xs font-semibold text-foreground flex items-start gap-1.5">
          {required && (
            <span className="inline-flex items-center rounded-full bg-rose-500/10 text-rose-700 ring-1 ring-rose-500/20 px-1.5 py-0 text-[9px] font-bold uppercase tracking-wider shrink-0">
              Required
            </span>
          )}
          <span>{title}</span>
        </p>
        <p className="mt-1 text-[10px] text-muted-foreground leading-snug">{detail}</p>
      </div>
    </label>
  );
}
