"use client";

/**
 * Patient profile page — view + edit + change password.
 *
 * Three cards stacked:
 *   1. Identity card    — avatar, name, mobile, health-score badge.
 *   2. Personal info    — read-mode field list, "Edit profile" CTA flips
 *                         it into an inline form (name / DOB / gender /
 *                         blood group / conditions / allergies / emergency
 *                         contact). Submits PATCH /api/patients/me/profile,
 *                         invalidates the dashboard query so the rest of
 *                         the portal picks up the new values.
 *   3. Account security — change-password card with current + new + confirm
 *                         fields. Submits POST /api/auth/patient/change-password.
 *   4. AI summary       — optional read-only card if the backend has one.
 */

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  User, Phone, Calendar, Droplets, Heart, Shield, Sparkles,
  Pencil, X, Save, Loader2, Lock, KeyRound, Bell, Users,
  HeartPulse, AlertTriangle,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { portalApi, patientAuthApi, type PatientProfileUpdate } from "@/lib/api";
import { useToast } from "@/lib/hooks/useToast";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { formatDate } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

// ── Helpers ────────────────────────────────────────────────────────────────

function ProfileField({ label, value, icon: Icon }: {
  label: string;
  value?: string | null;
  icon: React.ElementType;
}) {
  return (
    <div className="flex items-start gap-3 py-3 border-b last:border-0">
      <div className="h-8 w-8 rounded-full bg-muted/60 flex items-center justify-center shrink-0 mt-0.5">
        <Icon className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-xs text-muted-foreground">{label}</p>
        <p className="text-sm font-medium mt-0.5">{value || "—"}</p>
      </div>
    </div>
  );
}

function HealthScoreBadge({ score }: { score: number }) {
  const color = score >= 80 ? "text-green-700 bg-green-100 border-green-200"
    : score >= 60 ? "text-amber-700 bg-amber-100 border-amber-200"
    : "text-red-700 bg-red-100 border-red-200";
  const label = score >= 80 ? "Excellent" : score >= 60 ? "Fair" : "Needs Attention";
  return (
    <div className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-xs font-semibold ${color}`}>
      <Heart className="h-3 w-3" aria-hidden />
      {score}/100 · {label}
    </div>
  );
}

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] as const;
const GENDERS = ["male", "female", "other"] as const;

function splitCSV(s: string): string[] {
  return s.split(",").map((x) => x.trim()).filter(Boolean);
}

// ── Edit form ──────────────────────────────────────────────────────────────

interface EditFormProps {
  initial: {
    name: string;
    dob: string | null;
    gender: string | null;
    blood_group: string | null;
    conditions: string[];
    allergies: string[];
    emergency_contact: { name?: string; relation?: string; phone?: string } | null;
  };
  onCancel: () => void;
  onSaved: () => void;
}

function ProfileEditForm({ initial, onCancel, onSaved }: EditFormProps) {
  const { t } = useI18n();
  const { toast } = useToast();
  const qc = useQueryClient();
  const setAuth = useAppStore((s) => s.setAuth);

  const [fullName, setFullName] = useState(initial.name);
  const [dob, setDob] = useState(initial.dob ?? "");
  const [gender, setGender] = useState(initial.gender ?? "");
  const [bloodGroup, setBloodGroup] = useState(initial.blood_group ?? "");
  const [conditionsRaw, setConditionsRaw] = useState((initial.conditions ?? []).join(", "));
  const [allergiesRaw, setAllergiesRaw] = useState((initial.allergies ?? []).join(", "));
  const ec = initial.emergency_contact ?? {};
  const [ecName, setEcName] = useState(ec.name ?? "");
  const [ecRelation, setEcRelation] = useState(ec.relation ?? "");
  const [ecPhone, setEcPhone] = useState(ec.phone ?? "");

  const mutation = useMutation({
    mutationFn: (body: PatientProfileUpdate) => portalApi.updateProfile(body),
    onSuccess: (updated) => {
      // Keep the navbar/sidebar in sync with the new display name.
      setAuth({ displayName: updated.name });
      qc.invalidateQueries({ queryKey: ["portal", "dashboard"] });
      toast({ title: t.portal.profileSaved });
      onSaved();
    },
    onError: () => {
      toast({ title: t.portal.profileSaveError, variant: "destructive" });
    },
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const body: PatientProfileUpdate = {
      full_name: fullName.trim() || undefined,
      date_of_birth: dob || null,
      gender: (gender as PatientProfileUpdate["gender"]) || null,
      blood_group: bloodGroup || null,
      conditions: splitCSV(conditionsRaw),
      allergies: splitCSV(allergiesRaw),
      emergency_contact: (ecName || ecRelation || ecPhone)
        ? { name: ecName || undefined, relation: ecRelation || undefined, phone: ecPhone || undefined }
        : null,
    };
    mutation.mutate(body);
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="grid sm:grid-cols-2 gap-3">
        <FormRow label="Full name" htmlFor="full_name" required>
          <Input id="full_name" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </FormRow>
        <FormRow label="Date of birth" htmlFor="dob">
          <Input id="dob" type="date" value={dob} max={new Date().toISOString().split("T")[0]} onChange={(e) => setDob(e.target.value)} />
        </FormRow>
        <FormRow label="Gender" htmlFor="gender">
          <select
            id="gender" value={gender} onChange={(e) => setGender(e.target.value)}
            className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
          >
            <option value="">Select…</option>
            {GENDERS.map((g) => <option key={g} value={g}>{g[0].toUpperCase() + g.slice(1)}</option>)}
          </select>
        </FormRow>
        <FormRow label="Blood group" htmlFor="bg">
          <select
            id="bg" value={bloodGroup} onChange={(e) => setBloodGroup(e.target.value)}
            className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
          >
            <option value="">Select…</option>
            {BLOOD_GROUPS.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
        </FormRow>
      </div>

      <FormRow label={t.portal.conditions} htmlFor="conditions" hint={t.portal.conditionsHint} icon={HeartPulse}>
        <Input id="conditions" value={conditionsRaw} onChange={(e) => setConditionsRaw(e.target.value)}
               placeholder="e.g. Hypertension, Type 2 Diabetes" />
      </FormRow>

      <FormRow label={t.portal.allergies} htmlFor="allergies" hint={t.portal.conditionsHint} icon={AlertTriangle}>
        <Input id="allergies" value={allergiesRaw} onChange={(e) => setAllergiesRaw(e.target.value)}
               placeholder="e.g. Penicillin, Peanuts" />
      </FormRow>

      <fieldset className="rounded-lg border p-3">
        <legend className="text-xs font-medium px-1 text-muted-foreground">
          {t.portal.emergencyContact}
        </legend>
        <div className="grid sm:grid-cols-3 gap-2 mt-1">
          <Input value={ecName} onChange={(e) => setEcName(e.target.value)} placeholder={t.portal.emergencyName} />
          <Input value={ecRelation} onChange={(e) => setEcRelation(e.target.value)} placeholder={t.portal.emergencyRelation} />
          <Input value={ecPhone} onChange={(e) => setEcPhone(e.target.value.replace(/\D/g, ""))} placeholder={t.portal.emergencyPhone} maxLength={10} />
        </div>
      </fieldset>

      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="ghost" onClick={onCancel} disabled={mutation.isPending}>
          <X className="h-4 w-4 mr-1.5" aria-hidden />
          {t.portal.cancelEdit}
        </Button>
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending
            ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
            : <Save className="h-4 w-4 mr-1.5" aria-hidden />}
          {t.portal.saveChanges}
        </Button>
      </div>
    </form>
  );
}

function FormRow({ label, htmlFor, children, required, hint, icon: Icon }: {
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

// ── Change password card ───────────────────────────────────────────────────

function ChangePasswordCard() {
  const { t } = useI18n();
  const { toast } = useToast();
  const [oldPwd, setOldPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [error, setError] = useState("");

  const mutation = useMutation({
    mutationFn: ({ oldP, newP }: { oldP: string; newP: string }) =>
      patientAuthApi.changePassword(oldP, newP),
    onSuccess: () => {
      toast({ title: t.portal.passwordChanged });
      setOldPwd(""); setNewPwd(""); setConfirmPwd(""); setError("");
    },
    onError: (err) => {
      const msg = err instanceof Error && err.message ? err.message : t.errors.generic;
      setError(msg.length < 200 ? msg : t.errors.generic);
    },
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (newPwd.length < 4) { setError(t.portal.passwordTooShort); return; }
    if (newPwd !== confirmPwd) { setError(t.portal.passwordsDoNotMatch); return; }
    mutation.mutate({ oldP: oldPwd, newP: newPwd });
  }

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base flex items-center gap-2">
          <Lock className="h-4 w-4 text-blue-600" aria-hidden />
          {t.portal.security}
        </CardTitle>
        <p className="text-xs text-muted-foreground">{t.portal.securityDesc}</p>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-3">
          <FormRow label={t.portal.currentPassword} htmlFor="old_pwd" required>
            <Input id="old_pwd" type="password" value={oldPwd}
              onChange={(e) => setOldPwd(e.target.value)} required autoComplete="current-password" />
          </FormRow>
          <div className="grid sm:grid-cols-2 gap-3">
            <FormRow label={t.portal.newPassword} htmlFor="new_pwd" required>
              <Input id="new_pwd" type="password" value={newPwd}
                onChange={(e) => setNewPwd(e.target.value)} required autoComplete="new-password" minLength={4} />
            </FormRow>
            <FormRow label={t.portal.confirmPassword} htmlFor="confirm_pwd" required>
              <Input id="confirm_pwd" type="password" value={confirmPwd}
                onChange={(e) => setConfirmPwd(e.target.value)} required autoComplete="new-password" minLength={4} />
            </FormRow>
          </div>

          {error && (
            <p className="text-xs text-destructive bg-destructive/5 border border-destructive/20 rounded-md p-2" role="alert">
              {error}
            </p>
          )}

          <div className="flex justify-end pt-1">
            <Button type="submit" disabled={mutation.isPending || !oldPwd || !newPwd || !confirmPwd}>
              {mutation.isPending
                ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
                : <KeyRound className="h-4 w-4 mr-1.5" aria-hidden />}
              {t.portal.changePasswordCta}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

// ── Notification preferences card ──────────────────────────────────────────
//
// Minimal client-side toggles for SMS / Email / Push channels. Persisted
// to localStorage under `regency.notifPrefs` for now — a follow-up sprint
// will move this to a backend `/api/patients/me/notification-preferences`
// endpoint so prefs sync across devices.

const NOTIF_PREFS_KEY = "regency.notifPrefs";

interface NotifPrefs {
  sms: boolean;
  email: boolean;
  push: boolean;
}

const DEFAULT_PREFS: NotifPrefs = { sms: true, email: true, push: false };

function NotificationPreferencesCard() {
  const { t } = useI18n();
  const { toast } = useToast();
  const [prefs, setPrefs] = useState<NotifPrefs>(DEFAULT_PREFS);

  // Hydrate from localStorage on mount — SSR can't read it.
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(NOTIF_PREFS_KEY);
      if (raw) setPrefs({ ...DEFAULT_PREFS, ...JSON.parse(raw) });
    } catch { /* ignore parse errors */ }
  }, []);

  function update(channel: keyof NotifPrefs, value: boolean) {
    const next = { ...prefs, [channel]: value };
    setPrefs(next);
    try {
      window.localStorage.setItem(NOTIF_PREFS_KEY, JSON.stringify(next));
      toast({ title: t.portal.notifPrefs.saved });
    } catch { /* ignore quota errors */ }
  }

  const channels: { key: keyof NotifPrefs; label: string; desc: string }[] = [
    { key: "sms",   label: t.portal.notifPrefs.sms,   desc: t.portal.notifPrefs.smsDesc },
    { key: "email", label: t.portal.notifPrefs.email, desc: t.portal.notifPrefs.emailDesc },
    { key: "push",  label: t.portal.notifPrefs.push,  desc: t.portal.notifPrefs.pushDesc },
  ];

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base flex items-center gap-2">
          <Bell className="h-4 w-4 text-blue-600" aria-hidden />
          {t.portal.notifPrefs.title}
        </CardTitle>
        <p className="text-xs text-muted-foreground">{t.portal.notifPrefs.description}</p>
      </CardHeader>
      <CardContent>
        <ul className="space-y-2">
          {channels.map(({ key, label, desc }) => (
            <li key={key} className="flex items-start justify-between gap-4 py-2 border-b last:border-0">
              <div className="min-w-0">
                <p className="text-sm font-semibold">{label}</p>
                <p className="text-xs text-muted-foreground mt-0.5">{desc}</p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={prefs[key]}
                onClick={() => update(key, !prefs[key])}
                className={cn(
                  "relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors",
                  prefs[key] ? "bg-blue-600" : "bg-muted-foreground/30",
                )}
              >
                <span
                  aria-hidden
                  className={cn(
                    "inline-block h-5 w-5 rounded-full bg-white shadow-md transform transition-transform",
                    prefs[key] ? "translate-x-5" : "translate-x-0",
                  )}
                />
              </button>
            </li>
          ))}
        </ul>
        <p className="text-[10px] text-muted-foreground mt-3 italic">
          {t.portal.notifPrefs.localOnlyNote}
        </p>
      </CardContent>
    </Card>
  );
}

// ── Page ───────────────────────────────────────────────────────────────────

export default function ProfilePage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const mobile = useAppStore((s) => s.mobile);
  const displayName = useAppStore((s) => s.displayName);
  const [editing, setEditing] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["portal", "dashboard"],
    queryFn: portalApi.dashboard,
    enabled: isAuthenticated,
  });

  const patient = data?.patient;
  const initials = useMemo(() => {
    const src = patient?.name ?? displayName ?? "P";
    return src.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase();
  }, [patient?.name, displayName]);

  if (!isAuthenticated) return null;

  return (
    <div className="space-y-6 max-w-3xl">
      <PortalPageHero
        title={t.portal.profile}
        subtitle={t.portal.profileSubtitle}
      />

      {isLoading || !patient ? (
        <div className="space-y-4">
          <Skeleton className="h-40 rounded-xl" />
          <Skeleton className="h-72 rounded-xl" />
          <Skeleton className="h-56 rounded-xl" />
        </div>
      ) : (
        <>
          {/* Identity card */}
          <Card>
            <CardContent className="pt-6 pb-6">
              <div className="flex flex-col sm:flex-row items-center sm:items-start gap-5">
                <div className="relative shrink-0">
                  <div className="h-20 w-20 rounded-full bg-gradient-to-br from-blue-500/20 to-blue-600/10 ring-2 ring-blue-500/30 flex items-center justify-center">
                    <span className="text-2xl font-bold text-blue-600">{initials}</span>
                  </div>
                  <div className="absolute -bottom-1 -right-1 h-6 w-6 rounded-full bg-green-500 border-2 border-background flex items-center justify-center">
                    <Shield className="h-3 w-3 text-white" aria-label="Verified" />
                  </div>
                </div>

                <div className="flex-1 text-center sm:text-left">
                  <h2 className="text-xl font-bold">{patient.name ?? displayName ?? "Patient"}</h2>
                  <p className="text-sm text-muted-foreground mt-0.5">
                    {mobile ? `+91 ${mobile}` : "Mobile not on file"}
                  </p>
                  {patient.health_score != null && (
                    <div className="mt-2">
                      <HealthScoreBadge score={patient.health_score} />
                    </div>
                  )}
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Personal info — read or edit */}
          <Card>
            <CardHeader className="pb-2 flex flex-row items-start justify-between gap-2">
              <CardTitle className="text-base flex items-center gap-2">
                <User className="h-4 w-4 text-blue-600" aria-hidden />
                Personal Information
              </CardTitle>
              {!editing && (
                <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
                  <Pencil className="h-3.5 w-3.5 mr-1.5" aria-hidden />
                  {t.portal.editProfile}
                </Button>
              )}
            </CardHeader>
            <CardContent>
              {editing ? (
                <ProfileEditForm
                  initial={{
                    name: patient.name ?? "",
                    dob: patient.dob,
                    gender: patient.gender,
                    blood_group: patient.blood_group,
                    conditions: patient.conditions,
                    allergies: patient.allergies,
                    emergency_contact: patient.emergency_contact,
                  }}
                  onCancel={() => setEditing(false)}
                  onSaved={() => setEditing(false)}
                />
              ) : (
                <>
                  <ProfileField label={t.common.phone} value={mobile ? `+91 ${mobile}` : null} icon={Phone} />
                  <ProfileField label="Date of Birth" value={patient.dob ? formatDate(patient.dob) : null} icon={Calendar} />
                  <ProfileField label="Gender" value={patient.gender ? patient.gender[0].toUpperCase() + patient.gender.slice(1) : null} icon={User} />
                  <ProfileField label="Blood Group" value={patient.blood_group} icon={Droplets} />
                  <ProfileField
                    label={t.portal.conditions}
                    value={patient.conditions.length ? patient.conditions.join(", ") : null}
                    icon={HeartPulse}
                  />
                  <ProfileField
                    label={t.portal.allergies}
                    value={patient.allergies.length ? patient.allergies.join(", ") : null}
                    icon={AlertTriangle}
                  />
                  {patient.emergency_contact && (patient.emergency_contact.name || patient.emergency_contact.phone) && (
                    <ProfileField
                      label={t.portal.emergencyContact}
                      value={[
                        patient.emergency_contact.name,
                        patient.emergency_contact.relation && `(${patient.emergency_contact.relation})`,
                        patient.emergency_contact.phone && `· ${patient.emergency_contact.phone}`,
                      ].filter(Boolean).join(" ")}
                      icon={Phone}
                    />
                  )}
                </>
              )}
            </CardContent>
          </Card>

          {/* Security */}
          <ChangePasswordCard />

          {/* Notification preferences */}
          <NotificationPreferencesCard />

          {/* Family members — placeholder for the dependent-profiles feature.
              Backend tables + delegation auth + switcher UI are a follow-up
              sprint; this card just announces the roadmap entry. */}
          <Card className="border-dashed">
            <CardHeader className="pb-2">
              <CardTitle className="text-base flex items-center justify-between gap-2">
                <span className="flex items-center gap-2">
                  <Users className="h-4 w-4 text-blue-600" aria-hidden />
                  {t.portal.family.title}
                </span>
                <Badge variant="secondary" className="text-[10px]">
                  {t.portal.family.comingSoon}
                </Badge>
              </CardTitle>
              <p className="text-xs text-muted-foreground">{t.portal.family.description}</p>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {t.portal.family.blurb}
              </p>
            </CardContent>
          </Card>

          {/* AI summary */}
          {patient.ai_summary && (
            <Card className="border-blue-200/60 bg-blue-50/40">
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-blue-600" aria-hidden />
                  {t.portal.aiSummary}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-foreground/80 leading-relaxed">{patient.ai_summary}</p>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
