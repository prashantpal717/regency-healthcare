"use client";

/**
 * VoiceBookingFlow — hands-free doctor-appointment booking for the public
 * Aria widget.
 *
 * A net-new, voice-first sibling of {@link BookingFlow}. Every step speaks its
 * prompt and captures ONE spoken reply, while showing the identical tap
 * targets in parallel — so a failed/absent recogniser never traps the user
 * (Web Speech is unavailable on Safari/iOS; there the flow is tap-only).
 *
 * Responsibilities:
 * - Drive the step machine: consent → language → symptom → city → doctor →
 *   mode → slots → identity → review → done.
 * - Route spoken symptoms through rule-based triage (`ariaApi.triage`) for
 *   specialty detection and emergency interception (→ {@link EmergencyModal}).
 * - Reuse the existing, channel-agnostic booking endpoints unchanged
 *   (`bookingSearch` / `doctorSessions` / `bookingSlots` / `bookingConfirm`);
 *   it adds NO booking logic of its own and stamps `channel: "voice"` so the
 *   DPDP consent row is recorded as `aria_voice_booking`.
 *
 * @remarks Public/guest flow. Logged-in family-member (roster) booking via
 *   `patient_id` is a planned follow-up — see the design plan, milestone 3.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  ArrowLeft, Check, CheckCircle2, Hospital, Shield, Video, X,
} from "lucide-react";

import {
  ariaApi, specialtiesApi, hospitalsApi,
  type AriaBookingDoctor, type AriaBookingSlot, type AriaOpdSession,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

import { useVoiceEngine } from "./useVoiceEngine";
import { VoiceMicButton } from "./VoiceMicButton";
import { EmergencyModal } from "./EmergencyModal";
import { useBookingRoster, type RosterMember } from "./useBookingRoster";
import {
  parseCity, parseMode, parseDoctorIndex, parseSlotIndex, parseYes, parseLanguage,
  parsePhoneDigits, spacedDigits,
} from "./voiceBookingParse";

type Step =
  | "consent" | "language" | "symptom" | "city"
  | "doctor" | "mode" | "slots" | "member" | "identity" | "review" | "done";
type ConsultMode = "opd" | "teleconsult";

interface VoiceBookingFlowProps {
  consentGiven: boolean;
  onGrantConsent: () => void;
  onClose: () => void;
  /** Push the confirmation message back into the chat transcript. */
  onBooked: (message: string) => void;
}

export function VoiceBookingFlow({
  consentGiven, onGrantConsent, onClose, onBooked,
}: VoiceBookingFlowProps) {
  const { t, lang, setLang } = useI18n();
  const vb = t.aria.voiceBooking;
  const b = t.aria.booking;
  const c = t.aria.consent;
  const voiceLang: "en" | "hi" = lang === "hi" ? "hi" : "en";

  const engine = useVoiceEngine();

  // Always open on the DPDP consent gate. Voice booking carries its own
  // consent purpose (`aria_voice_booking`), so it is captured for this flow
  // even if the user consented to the chat/click flow earlier this session.
  const [step, setStep] = useState<Step>("consent");
  const [emergency, setEmergency] = useState(false);
  const [hint, setHint] = useState(""); // transient "didn't catch that" line

  // ── Booking selections ──────────────────────────────────────────────────
  const [specialty, setSpecialty] = useState("");
  const [city, setCity] = useState("");
  const [doctor, setDoctor] = useState<AriaBookingDoctor | null>(null);
  const [mode, setMode] = useState<ConsultMode | null>(null);
  const [session, setSession] = useState<AriaOpdSession | null>(null);
  const [slot, setSlot] = useState<AriaBookingSlot | null>(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [complaint, setComplaint] = useState("");

  // Family-member roster (signed-in patients). When present, the flow inserts
  // a "who is this for?" step and books via the chosen member's patient_id.
  const roster = useBookingRoster();
  const [memberPatientId, setMemberPatientId] = useState<string | null>(null);
  const hasRoster = roster.enabled && roster.members.length > 0;
  const afterSlotsStep: Step = hasRoster ? "member" : "identity";

  const cardRef = useRef<HTMLDivElement>(null);

  // ── Reference data ──────────────────────────────────────────────────────
  const specialtiesQuery = useQuery({
    queryKey: ["aria-voice-specialties"],
    queryFn: () => specialtiesApi.list(),
    staleTime: 5 * 60_000,
  });
  const hospitalsQuery = useQuery({
    queryKey: ["aria-voice-hospitals"],
    queryFn: () => hospitalsApi.list(),
    staleTime: 5 * 60_000,
  });
  const cityOptions = (hospitalsQuery.data ?? [])
    .map((h) => h.city)
    .filter((v, i, arr) => v && arr.indexOf(v) === i)
    .sort((a, z) => a.localeCompare(z));

  const doctorsQuery = useQuery({
    queryKey: ["aria-voice-doctors", specialty, city],
    queryFn: () => ariaApi.bookingSearch({ specialty: specialty || undefined, city: city || undefined }),
    enabled: step === "doctor" && Boolean(specialty),
    staleTime: 60_000,
  });
  const sessionsQuery = useQuery({
    queryKey: ["aria-voice-sessions", doctor?.id],
    queryFn: () => ariaApi.doctorSessions(doctor!.id, 14),
    enabled: Boolean(doctor) && mode === "opd",
    staleTime: 30_000,
  });
  const slotsQuery = useQuery({
    queryKey: ["aria-voice-slots", doctor?.id],
    queryFn: () => ariaApi.bookingSlots(doctor!.id, new Date(Date.now() + 86_400_000).toISOString().slice(0, 10)),
    enabled: Boolean(doctor) && mode === "teleconsult",
    staleTime: 30_000,
  });

  const triageMutation = useMutation({ mutationFn: (s: string) => ariaApi.triage(s, voiceLang) });
  const confirmMutation = useMutation({ mutationFn: ariaApi.bookingConfirm });

  // ── Per-step spoken prompt ──────────────────────────────────────────────
  const promptFor = useCallback(
    (s: Step): string => {
      switch (s) {
        case "consent": return c.body;
        case "language": return vb.prompt.language;
        case "symptom": return vb.prompt.symptom;
        case "city": return vb.prompt.city;
        case "doctor": return vb.prompt.doctor;
        case "mode": return vb.prompt.mode;
        case "slots": return mode === "opd" ? vb.prompt.session : vb.prompt.slot;
        case "member": return b.member.who;
        case "identity": return name ? vb.prompt.phone : vb.prompt.name;
        case "review": return vb.prompt.review;
        default: return "";
      }
    },
    [c.body, vb.prompt, b.member.who, mode, name],
  );

  // Speak the current step's prompt on entry. This is the SINGLE place prompts
  // are voiced; handlers just advance `step` and let this effect speak.
  useEffect(() => {
    if (!engine.supported || step === "done") return;
    void engine.speak(promptFor(step), voiceLang);
    setHint("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step]);

  useEffect(() => {
    cardRef.current?.scrollTo({ top: cardRef.current.scrollHeight, behavior: "smooth" });
  }, [step]);

  const notCaught = useCallback(() => {
    setHint(vb.notRecognized);
    void engine.speak(vb.notRecognized, voiceLang);
  }, [engine, vb.notRecognized, voiceLang]);

  // ── Selection handlers (shared by voice + tap) ──────────────────────────
  const chooseCity = useCallback((value: string) => { setCity(value); setStep("doctor"); }, []);
  const chooseDoctor = useCallback((doc: AriaBookingDoctor) => { setDoctor(doc); setStep("mode"); }, []);
  const chooseMode = useCallback((m: ConsultMode) => { setMode(m); setStep("slots"); }, []);

  // Book for a roster member: carry their id + the account phone into review.
  const chooseMember = useCallback((m: RosterMember) => {
    setMemberPatientId(m.patientId);
    setName(m.name);
    setPhone(roster.phone ?? "");
    setStep("review");
  }, [roster.phone]);
  // "Someone else" → fall back to the manual name/phone capture.
  const chooseSomeoneElse = useCallback(() => {
    setMemberPatientId(null);
    setName("");
    setPhone("");
    setStep("identity");
  }, []);

  const runTriage = useCallback(
    async (symptomText: string) => {
      setComplaint(symptomText);
      try {
        const res = await triageMutation.mutateAsync(symptomText);
        if (res.emergency) {
          setEmergency(true);
          void engine.speak(vb.emergencySpoken, voiceLang);
          return;
        }
        setSpecialty(res.recommended_specialty);
        await engine.speak(`${vb.detectedPrefix} ${res.recommended_specialty}.`, voiceLang);
        setStep("city");
      } catch {
        notCaught();
      }
    },
    [triageMutation, engine, vb.emergencySpoken, vb.detectedPrefix, voiceLang, notCaught],
  );

  const submitBooking = useCallback(async () => {
    if (!consentGiven || !doctor || !mode) return;
    if (mode === "opd" && !session) return;
    if (mode === "teleconsult" && !slot) return;
    const res = await confirmMutation.mutateAsync({
      doctor_id: doctor.id,
      appt_type: mode,
      ...(mode === "opd" ? { session_id: session!.id } : { slot_id: slot!.id }),
      chief_complaint: complaint.trim() || "General consultation",
      // Roster member → send patient_id + account phone (backend re-validates
      // ownership); guest / "someone else" → the captured name + phone.
      ...(memberPatientId
        ? { patient_id: memberPatientId, patient_name: name, patient_phone: roster.phone ?? "" }
        : { patient_name: name.trim(), patient_phone: phone.trim() }),
      language: voiceLang,
      consent_given: true,
      channel: "voice",
    });
    if (res.success) {
      setStep("done");
      void engine.speak(res.message, voiceLang);
      onBooked(res.message);
    } else {
      setHint(res.message);
      void engine.speak(res.message, voiceLang);
    }
  }, [consentGiven, doctor, mode, session, slot, complaint, name, phone, memberPatientId, roster.phone, voiceLang, confirmMutation, engine, onBooked]);

  // ── Route one captured utterance by step ────────────────────────────────
  const handleTranscript = useCallback(
    async (text: string) => {
      if (!text) { notCaught(); return; }
      const maybeLang = parseLanguage(text);
      if (maybeLang && maybeLang !== voiceLang) setLang(maybeLang);

      switch (step) {
        case "language": {
          // Map the spoken language choice to the same action the buttons take.
          if (maybeLang) { setLang(maybeLang); setStep("symptom"); }
          else notCaught();
          return;
        }
        case "symptom": await runTriage(text); return;
        case "city": {
          const match = parseCity(text, cityOptions);
          match ? chooseCity(match) : notCaught();
          return;
        }
        case "doctor": {
          const docs = doctorsQuery.data?.doctors ?? [];
          const idx = parseDoctorIndex(text, docs.map((d) => d.full_name));
          idx !== null ? chooseDoctor(docs[idx]) : notCaught();
          return;
        }
        case "mode": {
          const m = parseMode(text);
          m ? chooseMode(m) : notCaught();
          return;
        }
        case "member": {
          const low = text.toLowerCase();
          if (/\b(someone else|somebody else|other|new)\b/.test(low) || text.includes("कोई और")) {
            chooseSomeoneElse();
          } else if (/\b(myself|me|self)\b/.test(low) || text.includes("स्वयं") || text.includes("मैं")) {
            chooseMember(roster.members[0]);
          } else {
            const idx = parseDoctorIndex(text, roster.members.map((m) => m.name));
            idx !== null ? chooseMember(roster.members[idx]) : notCaught();
          }
          return;
        }
        case "identity": {
          if (!name) {
            setName(text);
            await engine.speak(`${vb.ask.nameHeard} ${text}. ${vb.ask.isThatRight}`, voiceLang);
          } else {
            const digits = parsePhoneDigits(text);
            if (digits.length >= 10) {
              setPhone(digits);
              await engine.speak(`${vb.ask.phoneHeard} ${spacedDigits(digits)}. ${vb.ask.isThatRight}`, voiceLang);
            } else {
              notCaught();
            }
          }
          return;
        }
        case "slots": {
          // Parse a spoken time/session and select the matching slot.
          if (mode === "opd") {
            const sessions = sessionsQuery.data?.opd_sessions ?? [];
            const idx = parseSlotIndex(
              text,
              sessions.map((s) => `${s.weekday} ${s.session_date} ${s.start_time}`),
            );
            if (idx !== null && !sessions[idx].is_full) { setSession(sessions[idx]); setStep(afterSlotsStep); }
            else notCaught();
          } else {
            const slots = slotsQuery.data?.slots ?? [];
            const idx = parseSlotIndex(text, slots.map((s) => s.start_time));
            if (idx !== null) { setSlot(slots[idx]); setStep(afterSlotsStep); }
            else notCaught();
          }
          return;
        }
        case "review": {
          parseYes(text) ? await submitBooking() : notCaught();
          return;
        }
        default: return;
      }
    },
    [step, mode, voiceLang, setLang, notCaught, runTriage, cityOptions, chooseCity,
     doctorsQuery.data, sessionsQuery.data, slotsQuery.data, chooseDoctor, chooseMode, name,
     afterSlotsStep, roster.members, chooseMember, chooseSomeoneElse, engine, vb.ask, submitBooking],
  );

  const handleListen = useCallback(async () => {
    const text = await engine.listenOnce(voiceLang);
    await handleTranscript(text);
  }, [engine, voiceLang, handleTranscript]);

  // ── Render helpers ──────────────────────────────────────────────────────
  const micBar = engine.supported ? (
    <VoiceMicButton
      state={engine.state}
      labels={vb.mic}
      onListen={() => void handleListen()}
      onStop={engine.stopListening}
      onBarge={engine.barge}
    />
  ) : (
    <p className="text-[10px] text-amber-700 dark:text-amber-400 text-center px-2 py-1">{vb.unsupportedNotice}</p>
  );

  const backButton = (to: Step) => (
    <Button variant="ghost" size="sm" onClick={() => setStep(to)} className="h-6 px-1.5 gap-0.5 text-[10px]">
      <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
    </Button>
  );

  if (emergency) return <EmergencyModal onClose={() => { setEmergency(false); onClose(); }} />;

  return (
    <div className="mx-2 my-1.5 rounded-2xl border border-cyan-300/50 bg-white/95 dark:bg-slate-900/95 shadow-md overflow-hidden animate-in fade-in slide-in-from-bottom-2 duration-400">
      <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 bg-gradient-to-r from-cyan-500/95 via-blue-600/95 to-violet-600/95 text-white">
        <p className="font-semibold text-[11px] truncate">{vb.title}</p>
        <button type="button" onClick={onClose} aria-label={t.common.close}
          className="h-5 w-5 inline-flex items-center justify-center rounded-full hover:bg-white/25 transition-colors">
          <X className="h-3 w-3" aria-hidden />
        </button>
      </div>

      <div ref={cardRef} className="p-2.5 overflow-y-auto" style={{ maxHeight: "min(52vh, 380px)" }}>
        {/* Spoken prompt, always mirrored as text for the deaf/HoH + fallback. */}
        {step !== "done" && (
          <p className="text-[11px] font-medium text-center px-1 pb-1.5 leading-snug">{promptFor(step)}</p>
        )}
        {hint && <p className="text-[10px] text-rose-600 text-center pb-1">{hint}</p>}

        {step !== "consent" && step !== "done" && <div className="pb-1">{micBar}</div>}
        {engine.supported && step !== "consent" && step !== "done" && (
          <p className="text-[9px] text-muted-foreground text-center pb-1">{vb.orTapBelow}</p>
        )}

        {/* ── Consent ─────────────────────────────────────────────────── */}
        {step === "consent" && (
          <div className="rounded-lg border-2 border-cyan-400/60 bg-gradient-to-br from-cyan-50 to-violet-50 dark:from-cyan-950/40 dark:to-violet-950/40 p-2">
            <div className="flex items-start gap-1.5">
              <Shield className="h-3.5 w-3.5 text-cyan-600 shrink-0 mt-0.5" aria-hidden />
              <p className="text-[10px] leading-snug text-muted-foreground">{c.body}</p>
            </div>
            <div className="mt-2 flex gap-1.5">
              <Button size="sm" className="h-8 flex-1 gap-1 bg-cyan-600 hover:bg-cyan-700 text-white text-[11px]"
                onClick={() => { onGrantConsent(); setStep("language"); }}>
                <Check className="h-3 w-3" aria-hidden /> {c.accept}
              </Button>
              <Button size="sm" variant="outline" className="h-8 gap-1 text-[11px]" onClick={onClose}>
                <X className="h-3 w-3" aria-hidden /> {c.decline}
              </Button>
            </div>
          </div>
        )}

        {/* ── Language ────────────────────────────────────────────────── */}
        {step === "language" && (
          <div className="grid grid-cols-2 gap-2">
            {(["en", "hi"] as const).map((code) => (
              <button key={code} onClick={() => { setLang(code); setStep("symptom"); }}
                className={cn(
                  "rounded-xl border-2 py-3 text-[13px] font-bold transition-colors",
                  voiceLang === code ? "border-cyan-500 bg-cyan-50 dark:bg-cyan-950/40" : "border-cyan-200/60 hover:border-cyan-400",
                )}>
                {code === "en" ? "English" : "हिंदी"}
              </button>
            ))}
          </div>
        )}

        {/* ── Symptom → specialty (chips fallback) ────────────────────── */}
        {step === "symptom" && (
          <div className="space-y-1.5">
            {triageMutation.isPending && <Skeleton className="h-8 w-full rounded-lg" />}
            <div className="flex flex-wrap gap-1 justify-center">
              {(specialtiesQuery.data ?? []).map((s) => (
                <button key={s.id}
                  onClick={() => { setSpecialty(s.name); setComplaint(s.name); setStep("city"); }}
                  className="rounded-full border border-cyan-200/60 bg-white/70 hover:border-cyan-400 px-2.5 py-1 text-[10px] font-medium">
                  {s.name}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── City ────────────────────────────────────────────────────── */}
        {step === "city" && (
          <div className="space-y-1.5">
            {backButton("symptom")}
            <div className="grid gap-1.5">
              {cityOptions.map((cityName) => (
                <button key={cityName} onClick={() => chooseCity(cityName)}
                  className="rounded-xl border-2 border-cyan-200/60 hover:border-cyan-400 py-2.5 text-[12px] font-semibold">
                  {cityName}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── Doctor ──────────────────────────────────────────────────── */}
        {step === "doctor" && (
          <div className="space-y-1.5">
            {backButton("city")}
            {doctorsQuery.isLoading && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
            {doctorsQuery.data?.doctors.length === 0 && <p className="text-[10px] text-muted-foreground italic">{b.noResults}</p>}
            {(doctorsQuery.data?.doctors ?? []).map((doc) => (
              <button key={doc.id} onClick={() => chooseDoctor(doc)}
                className="w-full text-left rounded-lg border border-cyan-200/50 bg-white/70 hover:border-cyan-400 p-2">
                <p className="text-[12px] font-semibold truncate">{doc.full_name}</p>
                <p className="text-[9px] text-muted-foreground">{doc.specialty} · {doc.city}</p>
              </button>
            ))}
          </div>
        )}

        {/* ── Mode ────────────────────────────────────────────────────── */}
        {step === "mode" && doctor && (
          <div className="space-y-1.5">
            {backButton("doctor")}
            <button onClick={() => chooseMode("opd")}
              className="w-full text-left rounded-xl border-2 border-cyan-200/60 hover:border-cyan-400 p-2.5 flex items-center gap-2">
              <Hospital className="h-4 w-4 text-cyan-700 shrink-0" aria-hidden />
              <div><p className="text-[12px] font-semibold">{b.mode.opd}</p><p className="text-[9px] text-muted-foreground">{b.mode.opdHint}</p></div>
            </button>
            <button onClick={() => chooseMode("teleconsult")}
              className="w-full text-left rounded-xl border-2 border-cyan-200/60 hover:border-cyan-400 p-2.5 flex items-center gap-2">
              <Video className="h-4 w-4 text-violet-700 shrink-0" aria-hidden />
              <div><p className="text-[12px] font-semibold">{b.mode.teleconsult}</p><p className="text-[9px] text-muted-foreground">{b.mode.teleconsultHint}</p></div>
            </button>
          </div>
        )}

        {/* ── Slots (voice: spoken time/session, or tap) ──────────────── */}
        {step === "slots" && doctor && mode && (
          <div className="space-y-1.5">
            {backButton("mode")}
            {mode === "opd" ? (
              <>
                {sessionsQuery.isLoading && <Skeleton className="h-8 w-full rounded-lg" />}
                {sessionsQuery.data?.opd_sessions.length === 0 && <p className="text-[10px] text-muted-foreground italic">{b.noSlots}</p>}
                {(sessionsQuery.data?.opd_sessions ?? []).map((s) => (
                  <button key={s.id} disabled={s.is_full} onClick={() => { setSession(s); setStep(afterSlotsStep); }}
                    className={cn("w-full text-left rounded-md border py-2 px-2 text-[11px] flex justify-between",
                      s.is_full ? "border-slate-200/60 bg-slate-50 text-muted-foreground cursor-not-allowed" : "border-cyan-200/60 hover:border-cyan-400")}>
                    <span className="font-medium">{s.weekday} {s.session_date} · {s.start_time}</span>
                    <span className="text-[9px] text-muted-foreground">{s.is_full ? b.mode.sessionFull : `${s.tokens_remaining} ${b.mode.tokensLeft}`}</span>
                  </button>
                ))}
              </>
            ) : (
              <>
                {slotsQuery.isLoading && <Skeleton className="h-8 w-full rounded-lg" />}
                {slotsQuery.data?.slots.length === 0 && <p className="text-[10px] text-muted-foreground italic">{b.noSlots}</p>}
                <div className="grid grid-cols-3 gap-1">
                  {(slotsQuery.data?.slots ?? []).map((s) => (
                    <button key={s.id} onClick={() => { setSlot(s); setStep(afterSlotsStep); }}
                      className="rounded-md border border-cyan-200/60 hover:border-cyan-400 py-1.5 text-[11px] font-medium">
                      {s.start_time}
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {/* ── Member picker — signed-in patients: self or a dependent ──── */}
        {step === "member" && (
          <div className="space-y-1.5">
            {backButton("slots")}
            <div className="grid gap-1.5">
              {roster.members.map((m) => (
                <button key={m.patientId} onClick={() => chooseMember(m)}
                  className="rounded-xl border-2 border-cyan-200/60 hover:border-cyan-400 py-2.5 text-[12px] font-semibold">
                  {m.isSelf ? b.member.you : m.name}
                </button>
              ))}
              <button onClick={chooseSomeoneElse}
                className="rounded-xl border-2 border-dashed border-cyan-200/60 hover:border-cyan-400 py-2.5 text-[12px] font-medium text-muted-foreground">
                {b.member.someoneElse}
              </button>
            </div>
          </div>
        )}

        {/* ── Identity — name then phone, voice-first with tap fallback ── */}
        {step === "identity" && (
          <div className="space-y-1.5">
            {backButton(hasRoster ? "member" : "slots")}
            <label className="block text-[10px] font-medium">{b.namePlaceholder}</label>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder={b.namePlaceholder} className="h-8 text-[12px]" />
            <label className="block text-[10px] font-medium pt-0.5">{b.phonePlaceholder}</label>
            {/* Voice is the primary capture (spoken, read back for confirmation).
                The input is the fallback — editable so an unsupported browser
                still has a path, without a separate dial pad. */}
            <Input
              value={phone}
              onChange={(e) => setPhone(e.target.value.replace(/\D/g, "").slice(0, 15))}
              inputMode="tel"
              placeholder={b.phonePlaceholder}
              className="h-8 text-[13px] tracking-widest font-mono"
            />
            <Button size="sm" className="w-full h-8 bg-gradient-to-br from-cyan-500 to-violet-600 text-[12px]"
              disabled={!name.trim() || phone.trim().length < 10} onClick={() => setStep("review")}>
              {b.continue}
            </Button>
          </div>
        )}

        {/* ── Review ──────────────────────────────────────────────────── */}
        {step === "review" && doctor && mode && (
          <div className="space-y-1.5">
            {backButton(memberPatientId ? "member" : "identity")}
            <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5 space-y-0.5">
              <p className="text-[12px] font-semibold">{doctor.full_name}</p>
              <p className="text-[10px] text-muted-foreground">
                {mode === "opd" && session ? `${session.weekday} ${session.session_date} · ${session.start_time} (${b.mode.opd})`
                  : slot ? `${slot.date} · ${slot.start_time} (${b.mode.teleconsult})` : ""}
              </p>
              <p className="text-[10px]">{name} · <span className="font-mono">{phone}</span></p>
            </div>
            {/* Reason for visit — captured by voice at the symptom step; shown
                here so the patient can confirm or correct it before booking. */}
            <label className="block text-[10px] font-medium">{b.complaintPlaceholder}</label>
            <Input
              value={complaint}
              onChange={(e) => setComplaint(e.target.value)}
              placeholder={b.complaintPlaceholder}
              className="h-8 text-[12px]"
            />
            <Button size="sm" className="w-full h-9 bg-gradient-to-br from-cyan-500 to-violet-600 text-[12px]"
              disabled={confirmMutation.isPending} onClick={() => void submitBooking()}>
              {confirmMutation.isPending ? b.booking : b.confirmBooking}
            </Button>
          </div>
        )}

        {/* ── Done ────────────────────────────────────────────────────── */}
        {step === "done" && confirmMutation.data?.success && (
          <div className="text-center py-2 space-y-1.5">
            <CheckCircle2 className="h-10 w-10 text-emerald-500 mx-auto" aria-hidden />
            <p className="text-[13px] font-bold text-emerald-700 dark:text-emerald-400">{b.confirmed}</p>
            {confirmMutation.data.booking_reference && (
              <p className="text-[12px] font-mono font-bold text-emerald-700 dark:text-emerald-300">{confirmMutation.data.booking_reference}</p>
            )}
            {confirmMutation.data.token_number != null && (
              <p className="text-[11px]">{b.mode.yourToken}: <span className="font-bold">{confirmMutation.data.token_number}</span></p>
            )}
            <Button size="sm" className="mt-1 h-8 bg-gradient-to-br from-cyan-500 to-violet-600 text-[12px]" onClick={onClose}>
              {t.common.close}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
