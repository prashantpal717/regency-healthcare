"use client";

/**
 * BookingFlow — in-chat doctor appointment booking widget.
 *
 * Steps inside the Aria panel:
 *   1. Search   — pick a specialty + city; fetch up to 6 doctors.
 *   2. Mode     — in-person (OPD) or video (Teleconsult). These are
 *      genuinely different booking mechanisms, not two labels over one
 *      path — see `AriaBookingRequest` in `lib/api.ts`.
 *   3. Slots    — OPD: pick an upcoming session (token queue, no clock
 *      time). Teleconsult: pick a date + time slot (unchanged from before).
 *   4. Confirm  — collect name / phone + chief complaint; submit booking.
 *
 * The flow re-uses the consent latch from `useAriaChat` — if the user
 * already accepted DPDP consent earlier in the chat we skip the modal,
 * otherwise the consent step pops first.
 *
 * Why a dedicated component instead of more chat bubbles?
 * Conversational forms are slow and error-prone for structured data like
 * dates and phone numbers. A guided card with explicit affordances reduces
 * mis-typed phone numbers and avoids the LLM ever seeing a real PII string.
 */

import { useEffect, useRef, useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  CalendarClock, ChevronRight, Stethoscope, Building2, Star,
  CheckCircle2, ArrowLeft, X, Shield, Check, Hospital, Video, Ticket,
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

import { useBookingRoster } from "./useBookingRoster";

type Step = "search" | "mode" | "slots" | "confirm" | "done";
type ConsultMode = "opd" | "teleconsult";

interface BookingFlowProps {
  language: string;
  consentGiven: boolean;
  /** Grants DPDP consent inline (called when user taps "I consent" inside the card). */
  onGrantConsent: () => void;
  onClose: () => void;
  onBooked: (refMessage: string) => void;
}

function todayPlus(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

export function BookingFlow({
  language, consentGiven, onGrantConsent, onClose, onBooked,
}: BookingFlowProps) {
  const { t } = useI18n();
  const b = t.aria.booking;
  const c = t.aria.consent;

  const [step, setStep] = useState<Step>("search");
  // Ref to the consent banner so we can scroll it into view whenever the
  // user lands on the confirm step or hits submit without consent.
  const consentRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const scrollIntoView = (el: HTMLElement | null) => {
    if (!el) return;
    try { el.scrollIntoView({ behavior: "smooth", block: "start" }); } catch { /* noop */ }
  };

  // ── Search step state ────────────────────────────────────────────────
  const [specialty, setSpecialty] = useState("");
  const [city, setCity] = useState("");
  const [searchTriggered, setSearchTriggered] = useState(false);

  // ── Mode + slots step state ──────────────────────────────────────────
  const [selectedDoctor, setSelectedDoctor] = useState<AriaBookingDoctor | null>(null);
  const [mode, setMode] = useState<ConsultMode | null>(null);
  const [selectedDate, setSelectedDate] = useState(todayPlus(1));
  const [selectedSlot, setSelectedSlot] = useState<AriaBookingSlot | null>(null);
  const [selectedSession, setSelectedSession] = useState<AriaOpdSession | null>(null);

  // ── Confirm step state ───────────────────────────────────────────────
  const [patientName, setPatientName] = useState("");
  const [patientPhone, setPatientPhone] = useState("");
  const [chiefComplaint, setChiefComplaint] = useState("");

  // ── Family-member roster (signed-in patients only) ────────────────────
  // `memberChoice` holds a roster member's patient_id, "other" for a manual
  // guest entry, or null until the default (self) is applied on load.
  const roster = useBookingRoster();
  const [memberChoice, setMemberChoice] = useState<string | "other" | null>(null);
  useEffect(() => {
    if (roster.enabled && memberChoice === null && roster.members.length > 0) {
      setMemberChoice(roster.members[0].patientId);
    }
  }, [roster.enabled, roster.members, memberChoice]);
  const usingMember = roster.enabled && memberChoice !== null && memberChoice !== "other";

  // ── Dropdown option queries ──────────────────────────────────────────
  // Specialties: backend already returns a sorted list with name_en / name_hi.
  // The user picks one and we send the *English* canonical name through
  // ariaApi.bookingSearch — the backend expects the canonical name regardless
  // of the user's UI locale.
  const specialtiesQuery = useQuery({
    queryKey: ["aria-booking-specialties"],
    queryFn: () => specialtiesApi.list(),
    staleTime: 5 * 60_000, // catalogue doesn't change during a session
  });

  // Cities: derived from the hospitals list (Regency operates in Kanpur,
  // Lucknow, Gorakhpur today, but we don't want to hard-code that —
  // pulling from hospitals keeps the dropdown future-proof when a new
  // facility lands).
  const hospitalsQuery = useQuery({
    queryKey: ["aria-booking-hospitals"],
    queryFn: () => hospitalsApi.list(),
    staleTime: 5 * 60_000,
  });
  const cityOptions = (hospitalsQuery.data ?? [])
    .map((h) => h.city)
    .filter((v, i, arr) => v && arr.indexOf(v) === i)
    .sort((a, b) => a.localeCompare(b));

  // ── Doctor search query ──────────────────────────────────────────────
  const searchQuery = useQuery({
    queryKey: ["aria-booking-search", specialty, city],
    queryFn: () => ariaApi.bookingSearch({ specialty: specialty || undefined, city: city || undefined }),
    enabled: searchTriggered,
    staleTime: 60_000,
  });

  // ── Slot listing query (Teleconsult) ─────────────────────────────────
  const slotsQuery = useQuery({
    queryKey: ["aria-booking-slots", selectedDoctor?.id, selectedDate],
    queryFn: () => ariaApi.bookingSlots(selectedDoctor!.id, selectedDate),
    enabled: Boolean(selectedDoctor) && mode === "teleconsult",
    staleTime: 30_000,
  });

  // ── OPD session listing query — token queue, not a clock-time slot.
  // Fetched as soon as a doctor is picked (before the mode is chosen) so
  // the OPD session list is ready the instant the patient taps "In-person".
  const sessionsQuery = useQuery({
    queryKey: ["aria-booking-sessions", selectedDoctor?.id],
    queryFn: () => ariaApi.doctorSessions(selectedDoctor!.id, 14),
    enabled: Boolean(selectedDoctor),
    staleTime: 30_000,
  });

  // ── Confirm mutation ─────────────────────────────────────────────────
  const confirmMutation = useMutation({
    mutationFn: ariaApi.bookingConfirm,
  });

  // Scroll the consent banner into view whenever the user lands on the
  // confirm step without consent — guarantees they see it even on small
  // screens where the booking card extends past the chat panel viewport.
  useEffect(() => {
    if (step === "confirm" && !consentGiven) {
      requestAnimationFrame(() => scrollIntoView(consentRef.current));
    }
  }, [step, consentGiven]);

  const submitBooking = async () => {
    if (!consentGiven) {
      // Bring the consent banner back into view in case the user scrolled
      // past it and tapped submit on the disabled-style button.
      requestAnimationFrame(() => scrollIntoView(consentRef.current));
      return;
    }
    if (!selectedDoctor || !mode) return;
    if (mode === "opd" && !selectedSession) return;
    if (mode === "teleconsult" && !selectedSlot) return;

    // Signed-in family-member booking: send the chosen `patient_id` + the
    // account phone; the backend re-validates ownership against the roster.
    // Guests (or "someone else") keep the manual name/phone path.
    const member = roster.members.find((m) => m.patientId === memberChoice);
    const res = await confirmMutation.mutateAsync({
      doctor_id: selectedDoctor.id,
      appt_type: mode,
      ...(mode === "opd"
        ? { session_id: selectedSession!.id }
        : { slot_id: selectedSlot!.id }),
      chief_complaint: chiefComplaint.trim() || "General consultation",
      ...(usingMember && member
        ? { patient_id: member.patientId, patient_name: member.name, patient_phone: roster.phone ?? "" }
        : { patient_name: patientName.trim(), patient_phone: patientPhone.trim() }),
      language,
      consent_given: true,
    });
    if (res.success) {
      setStep("done");
      onBooked(res.message);
    }
  };

  // ── Render ───────────────────────────────────────────────────────────

  return (
    // Phase 4 — dropped `backdrop-blur-md`: at 95% opacity this card was an
    // invisible extra glass layer stacked on `AriaWidget`'s own blur.
    <div className="mx-2 my-1.5 rounded-2xl border border-cyan-300/50 bg-white/95 dark:bg-slate-900/95 shadow-md overflow-hidden animate-in fade-in slide-in-from-bottom-2 duration-400">
      {/* Header — glass band, compact 28px tall */}
      <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 bg-gradient-to-r from-cyan-500/95 via-blue-600/95 to-violet-600/95 text-white">
        <div className="flex items-center gap-1.5 min-w-0">
          <CalendarClock className="h-3 w-3 shrink-0" aria-hidden />
          <p className="font-semibold text-[11px] truncate">{b.title}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={t.common.close}
          className="h-5 w-5 inline-flex items-center justify-center rounded-full hover:bg-white/25 transition-colors"
        >
          <X className="h-3 w-3" aria-hidden />
        </button>
      </div>

      {/* Step body — scrolls within the card so the chat below stays visible */}
      <div
        ref={cardRef}
        className="p-2.5 overflow-y-auto"
        style={{ maxHeight: "min(46vh, 340px)" }}
      >
        {/* ── Search ──────────────────────────────────────────────────── */}
        {step === "search" && (
          <div className="space-y-1.5">
            <p className="text-[10px] text-muted-foreground">{b.searchHint}</p>

            {/* Specialty dropdown — sourced from /api/specialties. Empty
                string == "All specialties" so the backend search ignores
                the filter and returns the top-rated doctors across the
                catalogue. Falls back to a disabled placeholder while the
                catalogue is loading so the user doesn't see an empty
                select with no hint. */}
            <label className="block">
              <span className="sr-only">{b.specialtyLabel}</span>
              <select
                value={specialty}
                onChange={(e) => setSpecialty(e.target.value)}
                disabled={specialtiesQuery.isLoading}
                className={cn(
                  "w-full h-7 px-2 rounded-md border text-[11px] bg-white",
                  "border-cyan-200/60 focus:border-cyan-400 focus:ring-1 focus:ring-cyan-400/30 outline-none",
                  "disabled:opacity-60 disabled:cursor-not-allowed",
                )}
                aria-label={b.specialtyLabel}
              >
                <option value="">{b.specialtyAny}</option>
                {(specialtiesQuery.data ?? []).map((s) => (
                  <option key={s.id} value={s.name}>{s.name}</option>
                ))}
              </select>
            </label>

            {/* City dropdown — derived from /api/hospitals. We don't store a
                separate cities table; the unique set of `hospital.city`
                values is the truth (and we always have one hospital per
                city today). */}
            <label className="block">
              <span className="sr-only">{b.cityLabel}</span>
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                disabled={hospitalsQuery.isLoading}
                className={cn(
                  "w-full h-7 px-2 rounded-md border text-[11px] bg-white",
                  "border-cyan-200/60 focus:border-cyan-400 focus:ring-1 focus:ring-cyan-400/30 outline-none",
                  "disabled:opacity-60 disabled:cursor-not-allowed",
                )}
                aria-label={b.cityLabel}
              >
                <option value="">{b.cityAny}</option>
                {cityOptions.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </label>

            <Button
              size="sm"
              className="w-full h-7 gap-1 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
              onClick={() => setSearchTriggered(true)}
            >
              <Stethoscope className="h-3 w-3" aria-hidden />
              {b.findDoctors}
            </Button>

            {searchTriggered && searchQuery.isLoading && (
              <div className="space-y-1 pt-1">
                {Array.from({ length: 3 }).map((_, i) => (
                  <Skeleton key={i} className="h-11 w-full rounded-lg" />
                ))}
              </div>
            )}

            {searchTriggered && searchQuery.data?.doctors.length === 0 && (
              <p className="text-[10px] text-muted-foreground italic pt-1">{b.noResults}</p>
            )}

            {searchQuery.data?.doctors.map((doc) => (
              <button
                key={doc.id}
                onClick={() => { setSelectedDoctor(doc); setStep("mode"); }}
                className="w-full text-left rounded-lg border border-cyan-200/50 bg-white/70 hover:border-cyan-400 hover:bg-cyan-50/60 transition-colors p-2 flex items-center justify-between gap-1.5"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-[11px] font-semibold truncate">{doc.full_name}</p>
                  <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0 text-[9px] text-muted-foreground">
                    <span className="inline-flex items-center gap-0.5">
                      <Stethoscope className="h-2 w-2" aria-hidden />
                      {doc.specialty}
                    </span>
                    <span className="inline-flex items-center gap-0.5">
                      <Building2 className="h-2 w-2" aria-hidden />
                      {doc.city}
                    </span>
                    {doc.rating > 0 && (
                      <span className="inline-flex items-center gap-0.5 text-amber-600">
                        <Star className="h-2 w-2 fill-current" aria-hidden />
                        {doc.rating.toFixed(1)}
                      </span>
                    )}
                  </div>
                </div>
                <ChevronRight className="h-3 w-3 text-muted-foreground shrink-0" aria-hidden />
              </button>
            ))}
          </div>
        )}

        {/* ── Mode ────────────────────────────────────────────────────── */}
        {step === "mode" && selectedDoctor && (
          <div className="space-y-1.5">
            <Button
              variant="ghost" size="sm"
              onClick={() => { setStep("search"); setSelectedDoctor(null); setMode(null); }}
              className="h-6 px-1.5 gap-0.5 text-[10px]"
            >
              <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
            </Button>
            <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5">
              <p className="text-[11px] font-semibold">{selectedDoctor.full_name}</p>
              <p className="text-[9px] text-muted-foreground">
                {selectedDoctor.specialty} · {selectedDoctor.hospital}
              </p>
            </div>
            <p className="text-[10px] text-muted-foreground">{b.mode.title}</p>

            <button
              onClick={() => { setMode("opd"); setStep("slots"); }}
              className="w-full text-left rounded-lg border border-cyan-200/50 bg-white/70 hover:border-cyan-400 hover:bg-cyan-50/60 transition-colors p-2 flex items-center gap-2"
            >
              <div className="h-6 w-6 rounded-full bg-cyan-500/15 flex items-center justify-center shrink-0">
                <Hospital className="h-3 w-3 text-cyan-700" aria-hidden />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-semibold">{b.mode.opd}</p>
                <p className="text-[9px] text-muted-foreground">{b.mode.opdHint}</p>
              </div>
            </button>

            <button
              onClick={() => { setMode("teleconsult"); setStep("slots"); }}
              className="w-full text-left rounded-lg border border-cyan-200/50 bg-white/70 hover:border-cyan-400 hover:bg-cyan-50/60 transition-colors p-2 flex items-center gap-2"
            >
              <div className="h-6 w-6 rounded-full bg-violet-500/15 flex items-center justify-center shrink-0">
                <Video className="h-3 w-3 text-violet-700" aria-hidden />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-semibold">{b.mode.teleconsult}</p>
                <p className="text-[9px] text-muted-foreground">{b.mode.teleconsultHint}</p>
              </div>
            </button>
          </div>
        )}

        {/* ── Slots — OPD: session/token picker; Teleconsult: date+time ── */}
        {step === "slots" && selectedDoctor && mode && (
          <div className="space-y-1.5">
            <Button
              variant="ghost" size="sm"
              onClick={() => { setStep("mode"); setSelectedSlot(null); setSelectedSession(null); }}
              className="h-6 px-1.5 gap-0.5 text-[10px]"
            >
              <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
            </Button>
            <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5">
              <p className="text-[11px] font-semibold">{selectedDoctor.full_name}</p>
              <p className="text-[9px] text-muted-foreground">
                {selectedDoctor.specialty} · {selectedDoctor.hospital}
              </p>
            </div>

            {mode === "opd" ? (
              <>
                <label className="block text-[10px] font-medium">{b.mode.pickSession}</label>
                {sessionsQuery.isLoading && (
                  <div className="space-y-1 pt-1">
                    {Array.from({ length: 3 }).map((_, i) => (
                      <Skeleton key={i} className="h-8 w-full rounded-lg" />
                    ))}
                  </div>
                )}
                {sessionsQuery.data && sessionsQuery.data.opd_sessions.length === 0 && (
                  <p className="text-[10px] text-muted-foreground italic">{b.noSlots}</p>
                )}
                <div className="space-y-1 pt-0.5">
                  {(sessionsQuery.data?.opd_sessions ?? []).map((session) => {
                    const active = selectedSession?.id === session.id;
                    return (
                      <button
                        key={session.id}
                        disabled={session.is_full}
                        onClick={() => setSelectedSession(session)}
                        className={cn(
                          "w-full text-left rounded-md border text-[10px] py-1.5 px-2 transition-colors flex items-center justify-between gap-1.5",
                          session.is_full
                            ? "border-slate-200/60 bg-slate-50 text-muted-foreground cursor-not-allowed"
                            : active
                              ? "border-cyan-500 bg-gradient-to-br from-cyan-500 to-violet-600 text-white"
                              : "border-cyan-200/50 bg-white/70 hover:border-cyan-400",
                        )}
                      >
                        <span className="font-medium">
                          {session.weekday} {session.session_date} · {session.start_time}–{session.end_time}
                        </span>
                        <span className={cn(
                          "inline-flex items-center gap-0.5 text-[9px] shrink-0",
                          active ? "text-white/90" : "text-muted-foreground",
                        )}>
                          <Ticket className="h-2.5 w-2.5" aria-hidden />
                          {session.is_full
                            ? b.mode.sessionFull
                            : `${session.tokens_remaining} ${b.mode.tokensLeft}`}
                        </span>
                      </button>
                    );
                  })}
                </div>
                <Button
                  size="sm"
                  className="w-full h-7 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
                  disabled={!selectedSession}
                  onClick={() => setStep("confirm")}
                >
                  {b.continue}
                </Button>
              </>
            ) : (
              <>
                <label className="block text-[10px] font-medium">{b.pickDate}</label>
                <Input
                  type="date"
                  value={selectedDate}
                  min={todayPlus(0)}
                  max={todayPlus(60)}
                  onChange={(e) => setSelectedDate(e.target.value)}
                  className="h-7 text-[11px]"
                />

                {slotsQuery.isLoading && (
                  <div className="grid grid-cols-4 gap-1 pt-1">
                    {Array.from({ length: 8 }).map((_, i) => (
                      <Skeleton key={i} className="h-6 rounded-md" />
                    ))}
                  </div>
                )}

                {slotsQuery.data && slotsQuery.data.slots.length === 0 && (
                  <p className="text-[10px] text-muted-foreground italic">{b.noSlots}</p>
                )}

                {slotsQuery.data && slotsQuery.data.slots.length > 0 && (
                  <div className="grid grid-cols-4 gap-1 pt-0.5">
                    {slotsQuery.data.slots.map((slot) => {
                      const active = selectedSlot?.id === slot.id;
                      return (
                        <button
                          key={slot.id}
                          onClick={() => setSelectedSlot(slot)}
                          className={cn(
                            "rounded-md border text-[10px] font-medium py-1 transition-colors",
                            active
                              ? "border-cyan-500 bg-gradient-to-br from-cyan-500 to-violet-600 text-white"
                              : "border-cyan-200/50 bg-white/70 hover:border-cyan-400",
                          )}
                        >
                          {slot.start_time}
                        </button>
                      );
                    })}
                  </div>
                )}

                <Button
                  size="sm"
                  className="w-full h-7 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
                  disabled={!selectedSlot}
                  onClick={() => setStep("confirm")}
                >
                  {b.continue}
                </Button>
              </>
            )}
          </div>
        )}

        {/* ── Confirm ─────────────────────────────────────────────────── */}
        {step === "confirm" && selectedDoctor && mode && (mode === "opd" ? selectedSession : selectedSlot) && (
          <div className="space-y-1.5">
            <Button
              variant="ghost" size="sm"
              onClick={() => setStep("slots")}
              className="h-6 px-1.5 gap-0.5 text-[10px]"
            >
              <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
            </Button>

            <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5 space-y-0">
              <p className="text-[11px] font-semibold">{selectedDoctor.full_name}</p>
              <p className="text-[9px] text-muted-foreground">
                {mode === "opd" && selectedSession
                  ? `${selectedSession.weekday} ${selectedSession.session_date} · ${selectedSession.start_time}–${selectedSession.end_time} (${b.mode.opd})`
                  : `${selectedSlot!.date} · ${selectedSlot!.start_time} (${b.mode.teleconsult})`}
              </p>
            </div>

            {/* Family-member picker — signed-in patients can book for themselves
                or a caregiver dependent without re-typing name/phone. */}
            {roster.enabled && roster.members.length > 0 && (
              <div className="space-y-1">
                <label className="block text-[10px] font-medium">{b.member.bookingFor}</label>
                <div className="flex flex-wrap gap-1">
                  {roster.members.map((m) => (
                    <button
                      key={m.patientId}
                      type="button"
                      onClick={() => setMemberChoice(m.patientId)}
                      className={cn(
                        "rounded-full px-2.5 py-1 text-[10px] font-medium border transition-colors",
                        memberChoice === m.patientId
                          ? "border-cyan-500 bg-cyan-500 text-white"
                          : "border-cyan-200/60 hover:border-cyan-400",
                      )}
                    >
                      {m.isSelf ? b.member.you : m.name}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => setMemberChoice("other")}
                    className={cn(
                      "rounded-full px-2.5 py-1 text-[10px] font-medium border transition-colors",
                      memberChoice === "other"
                        ? "border-cyan-500 bg-cyan-500 text-white"
                        : "border-cyan-200/60 hover:border-cyan-400",
                    )}
                  >
                    {b.member.someoneElse}
                  </button>
                </div>
              </div>
            )}

            {/* Inline DPDP consent — always shown when consent missing,
                stays in-viewport with the form so user never loses sight. */}
            {!consentGiven && (
              <div
                ref={consentRef}
                className="rounded-lg border-2 border-cyan-400/60 bg-gradient-to-br from-cyan-50 to-violet-50 dark:from-cyan-950/40 dark:to-violet-950/40 p-2 shadow-sm"
              >
                <div className="flex items-start gap-1.5">
                  <div className="h-5 w-5 rounded-full bg-cyan-500/20 flex items-center justify-center shrink-0">
                    <Shield className="h-2.5 w-2.5 text-cyan-600" aria-hidden />
                  </div>
                  <div className="min-w-0">
                    <p className="text-[10px] font-bold leading-tight">{c.title}</p>
                    <p className="mt-0.5 text-[9px] leading-snug text-muted-foreground">
                      {c.body}
                    </p>
                  </div>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  <Button
                    size="sm"
                    className="h-6 gap-0.5 bg-cyan-600 hover:bg-cyan-700 text-white text-[10px] px-2"
                    onClick={onGrantConsent}
                  >
                    <Check className="h-2.5 w-2.5" aria-hidden />
                    {c.accept}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-6 gap-0.5 text-[10px] px-2"
                    onClick={onClose}
                  >
                    <X className="h-2.5 w-2.5" aria-hidden />
                    {c.decline}
                  </Button>
                </div>
              </div>
            )}

            {/* Manual name/phone only when NOT booking for a roster member. */}
            {!usingMember && (
              <>
                <Input
                  placeholder={b.namePlaceholder}
                  value={patientName}
                  onChange={(e) => setPatientName(e.target.value)}
                  className="h-7 text-[11px]"
                />
                <Input
                  placeholder={b.phonePlaceholder}
                  value={patientPhone}
                  onChange={(e) => setPatientPhone(e.target.value.replace(/[^\d+]/g, ""))}
                  inputMode="tel"
                  maxLength={15}
                  className="h-7 text-[11px]"
                />
              </>
            )}
            <Input
              placeholder={b.complaintPlaceholder}
              value={chiefComplaint}
              onChange={(e) => setChiefComplaint(e.target.value)}
              className="h-7 text-[11px]"
            />

            <Button
              size="sm"
              className="w-full h-7 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
              disabled={
                confirmMutation.isPending ||
                !chiefComplaint.trim() ||
                (!usingMember && (!patientName.trim() || patientPhone.trim().length < 10))
              }
              onClick={submitBooking}
            >
              {confirmMutation.isPending
                ? b.booking
                : !consentGiven
                  ? b.consentRequired
                  : b.confirmBooking}
            </Button>

            {confirmMutation.data && !confirmMutation.data.success && (
              <p className="text-[10px] text-red-600 break-words">{confirmMutation.data.message}</p>
            )}
          </div>
        )}

        {/* ── Done ────────────────────────────────────────────────────── */}
        {step === "done" && confirmMutation.data?.success && (
          <div className="text-center py-2 space-y-1.5">
            <CheckCircle2 className="h-9 w-9 text-emerald-500 mx-auto" aria-hidden />
            <p className="text-[12px] font-bold text-emerald-700 dark:text-emerald-400">
              {b.confirmed}
            </p>
            {confirmMutation.data.booking_reference && (
              <div className="inline-flex items-center gap-1 rounded-full bg-emerald-50 dark:bg-emerald-950/40 px-2 py-1 border border-emerald-300/60">
                <span className="text-[9px] uppercase tracking-wider text-muted-foreground">
                  Ref
                </span>
                <span className="text-[11px] font-bold text-emerald-700 dark:text-emerald-300 font-mono">
                  {confirmMutation.data.booking_reference}
                </span>
              </div>
            )}
            {/* OPD bookings return a token number + ETA instead of a clock
                time the patient already picked — surface it here. */}
            {confirmMutation.data.token_number != null && (
              <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5 mx-2">
                <p className="text-[10px]">
                  {b.mode.yourToken}: <span className="font-bold">{confirmMutation.data.token_number}</span>
                </p>
                {confirmMutation.data.estimated_visit_time && (
                  <p className="text-[9px] text-muted-foreground">
                    {b.mode.estimatedVisit}: {confirmMutation.data.estimated_visit_time}
                  </p>
                )}
              </div>
            )}
            <p className="text-[10px] text-muted-foreground px-2">{b.confirmedHint}</p>
            <Button
              size="sm"
              className="mt-0.5 h-7 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
              onClick={onClose}
            >
              {t.common.close}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
