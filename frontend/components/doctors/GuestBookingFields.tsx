"use client";

/**
 * GuestBookingFields — OTP-verified identity for guest bookings (M19.9-FIX6).
 *
 * Shared by both public booking flows (OPD token via `OpdBookingPanel` and
 * Teleconsult slot on the doctor-detail page) so the identity step is
 * identical everywhere. Two steps:
 *
 *   1. **Verify phone** — Send code → enter OTP → Verify
 *      (`POST /appointments/identify`; dev OTP is 1234). This returns the
 *      patient roster for that number and marks it verified for 5 min.
 *   2. **Who is this for?**
 *      - roster has patients → a dropdown (self + family) + "Add a new patient";
 *      - roster empty (or "add new") → Name + Date-of-birth (only these two —
 *        the rest is completed later in the patient portal).
 *
 * The component owns all of this state and pushes a `GuestIdentity` up via
 * `onChange`; the parent uses `identity.ready` to gate its submit button and
 * builds the booking request from the identity (existing `patientId` OR new
 * `name` + `dob`, plus the verified `phone`).
 */

import { useState, useRef, useEffect, useCallback } from "react";
import { Loader2, ShieldCheck, Check, UserRound, Pencil } from "lucide-react";

import { authApi, appointmentsApi, type PatientRosterEntry } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface GuestIdentity {
  phone: string;
  verified: boolean;
  patientId?: string;
  newName?: string;
  newDob?: string;   // ISO YYYY-MM-DD
  ready: boolean;    // verified AND a valid patient selection / new-patient entry
}

interface Props {
  onChange: (identity: GuestIdentity) => void;
}

const RESEND_SECONDS = 30;
const NEW = "__new__";

export function GuestBookingFields({ onChange }: Props) {
  const { t } = useI18n();
  const o = t.appointments.otp;
  const { toast } = useToast();

  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [sending, setSending] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [sent, setSent] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  const [verified, setVerified] = useState(false);
  const [roster, setRoster] = useState<PatientRosterEntry[]>([]);
  const [selected, setSelected] = useState<string>(NEW); // patientId | NEW
  const [newName, setNewName] = useState("");
  const [newDob, setNewDob] = useState("");

  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  useEffect(() => () => { if (timerRef.current) clearInterval(timerRef.current); }, []);

  const phoneValid = phone.trim().replace(/\D/g, "").length >= 10;
  const isNew = selected === NEW;
  const newValid = newName.trim().length >= 2 && !!newDob;

  // Push identity up whenever anything relevant changes.
  useEffect(() => {
    const ready =
      verified && (isNew ? newValid : !!selected);
    onChange({
      phone: phone.trim(),
      verified,
      patientId: !isNew ? selected : undefined,
      newName: isNew ? newName.trim() : undefined,
      newDob: isNew ? newDob : undefined,
      ready,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [verified, selected, isNew, newName, newDob, phone, newValid]);

  const startCooldown = useCallback(() => {
    setCooldown(RESEND_SECONDS);
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = setInterval(() => {
      setCooldown((c) => {
        if (c <= 1 && timerRef.current) clearInterval(timerRef.current);
        return c - 1;
      });
    }, 1000);
  }, []);

  async function sendCode() {
    if (!phoneValid) { toast({ title: o.enterPhoneFirst, variant: "destructive" }); return; }
    setSending(true);
    try {
      await authApi.sendOtp(phone.trim());
      setSent(true);
      startCooldown();
      toast({ title: o.codeSent.replace("{phone}", phone.trim()) });
    } catch {
      toast({ title: o.sendFailed, variant: "destructive" });
    } finally {
      setSending(false);
    }
  }

  async function verify() {
    setVerifying(true);
    try {
      const res = await appointmentsApi.identify(phone.trim(), otp.trim());
      setVerified(true);
      setRoster(res.patients);
      setSelected(res.patients.length ? res.patients[0].id : NEW);
    } catch {
      toast({ title: o.invalidCode, variant: "destructive" });
    } finally {
      setVerifying(false);
    }
  }

  function changeNumber() {
    setVerified(false);
    setRoster([]);
    setOtp("");
    setSent(false);
    setSelected(NEW);
    setNewName("");
    setNewDob("");
  }

  const todayIso = new Date().toISOString().slice(0, 10);

  return (
    <div className="rounded-xl border bg-muted/20 p-3.5 space-y-3">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
        <UserRound className="h-3.5 w-3.5 text-primary" aria-hidden />
        {o.yourDetails}
      </p>

      {/* ── Step 1: verify phone ── */}
      {!verified ? (
        <>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-muted-foreground">{o.phoneLabel}</label>
            <div className="flex gap-2">
              <Input
                className="flex-1 min-w-0"
                placeholder={o.phonePlaceholder}
                value={phone}
                onChange={(e) => setPhone(e.target.value.replace(/\D/g, "").slice(0, 10))}
                inputMode="numeric"
                maxLength={10}
              />
              <Button
                type="button" variant={sent ? "outline" : "default"}
                className="shrink-0 whitespace-nowrap tabular-nums"
                disabled={sending || !phoneValid || cooldown > 0}
                onClick={sendCode}
              >
                {sending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
                {sending ? o.sending : cooldown > 0 ? o.resendIn.replace("{n}", String(cooldown)) : sent ? o.resend : o.sendCode}
              </Button>
            </div>
          </div>

          {sent && (
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">{o.codeLabel}</label>
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <ShieldCheck className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
                  <Input
                    className="pl-9 tracking-[0.3em] font-medium"
                    placeholder={o.codePlaceholder}
                    value={otp}
                    onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    inputMode="numeric" maxLength={6}
                  />
                </div>
                <Button
                  type="button" className="shrink-0"
                  disabled={verifying || otp.trim().length < 4}
                  onClick={verify}
                >
                  {verifying && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
                  {verifying ? o.verifying : o.verifyCta}
                </Button>
              </div>
            </div>
          )}
          <p className="text-[11px] text-muted-foreground">
            {sent ? o.codeSent.replace("{phone}", phone.trim()) : o.hint}
          </p>
        </>
      ) : (
        /* ── Step 2: who is this for? ── */
        <>
          <div className="flex items-center justify-between gap-2 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-1.5">
            <span className="flex items-center gap-1.5 text-xs font-medium text-emerald-800">
              <Check className="h-3.5 w-3.5" aria-hidden />
              {o.verified} · {phone.trim()}
            </span>
            <button
              type="button" onClick={changeNumber}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 hover:underline"
            >
              <Pencil className="h-3 w-3" aria-hidden />
              {o.changeNumber}
            </button>
          </div>

          {roster.length > 0 && (
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">{o.bookingFor}</label>
              <select
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
                className={cn(
                  "w-full h-10 rounded-md border border-input bg-background px-3 text-sm",
                  "focus:outline-none focus:ring-2 focus:ring-ring",
                )}
              >
                {roster.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}{p.age != null ? ` (${p.age})` : ""}
                  </option>
                ))}
                <option value={NEW}>{o.addNewPatient}</option>
              </select>
            </div>
          )}

          {isNew && (
            <div className="space-y-2 rounded-lg border bg-background p-3">
              {roster.length > 0 && (
                <p className="text-[11px] font-semibold text-foreground">{o.newPatientTitle}</p>
              )}
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-muted-foreground">{o.nameLabel}</label>
                <Input placeholder={o.namePlaceholder} value={newName} onChange={(e) => setNewName(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-muted-foreground">{o.dobLabel}</label>
                <Input type="date" max={todayIso} value={newDob} onChange={(e) => setNewDob(e.target.value)} />
              </div>
              <p className="text-[11px] text-muted-foreground">{o.dobHint}</p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
