"use client";

/**
 * Front Desk — Book / Walk-in (M19.10) — /frontdesk/book
 *
 * Reception's booking surface. Four steps in one screen:
 *   1. Patient  — search an existing patient (id from search).
 *   2. Type     — OPD token or Teleconsult slot.
 *   3. Doctor   — pick the doctor.
 *   4. When     — an OPD session (token) or a Teleconsult day + slot.
 *
 * A walk-in/override toggle bypasses the cap/no-show/overlap guard
 * (reception is the authorised override) and surfaces an overlap_warning
 * as a soft confirm instead of a hard block.
 */

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Search, Stethoscope, CalendarPlus, Loader2, CheckCircle2, AlertTriangle, X, User,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  frontDeskApi, doctorsApi, sessionsApi,
  type FrontDeskPatient, type DoctorCard, type OpdSessionOption,
  type TeleconsultDay, type Slot, ApiError,
} from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { FrontDeskPageHeader } from "@/components/frontdesk/PageHeader";
import { cn } from "@/lib/utils";

type Mode = "opd" | "tele";

function tmpl(s: string, vars: Record<string, string | number>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

function StepHeader({ n, label }: { n: number; label: string }) {
  return (
    <div className="flex items-center gap-2 mb-3">
      <span className="h-6 w-6 rounded-full bg-violet-600 text-white text-xs font-bold flex items-center justify-center">
        {n}
      </span>
      <h2 className="text-sm font-bold tracking-wider text-muted-foreground uppercase">{label}</h2>
    </div>
  );
}

export default function FrontDeskBookPage() {
  const { t } = useI18n();
  const b = t.frontDesk.book;

  // ── Step 1: patient ──
  const [patient, setPatient] = useState<FrontDeskPatient | null>(null);
  const [pq, setPq] = useState("");
  const { data: patientResults = [], isFetching: searchingPatients } = useQuery({
    queryKey: ["frontdesk", "book", "patient-search", pq.trim()],
    queryFn: () => frontDeskApi.searchPatients(pq.trim()),
    enabled: !patient && pq.trim().length >= 2,
    staleTime: 10_000,
  });

  // ── Step 2: mode ──
  const [mode, setMode] = useState<Mode>("opd");

  // ── Step 3: doctor ──
  const [doctor, setDoctor] = useState<DoctorCard | null>(null);
  const [dq, setDq] = useState("");
  const { data: doctorResults = [], isFetching: searchingDoctors } = useQuery({
    queryKey: ["frontdesk", "book", "doctor-search", dq.trim()],
    queryFn: () => doctorsApi.list({ search: dq.trim() }),
    enabled: !doctor && dq.trim().length >= 2,
    staleTime: 30_000,
  });

  // ── Step 4: when ──
  const [sessionId, setSessionId] = useState<string | null>(null);   // OPD
  const [teleDay, setTeleDay] = useState<string | null>(null);       // Tele day
  const [slotId, setSlotId] = useState<string | null>(null);         // Tele slot

  const { data: sessionsData, isLoading: loadingSessions } = useQuery({
    queryKey: ["frontdesk", "book", "sessions", doctor?.id],
    queryFn: () => sessionsApi.forDoctor(doctor!.id),
    enabled: !!doctor,
  });
  const { data: slotGroups = [], isFetching: loadingSlots } = useQuery({
    queryKey: ["frontdesk", "book", "slots", doctor?.id, teleDay],
    queryFn: () => doctorsApi.slots(doctor!.id, teleDay!),
    enabled: !!doctor && mode === "tele" && !!teleDay,
  });
  const slots: Slot[] = slotGroups[0]?.slots ?? [];

  // ── Booking details ──
  const [isWalkIn, setIsWalkIn] = useState(false);
  const [complaint, setComplaint] = useState("");
  const [done, setDone] = useState<{ msg: string; warn: boolean } | null>(null);

  function resetWhen() {
    setSessionId(null); setTeleDay(null); setSlotId(null);
  }
  function pickDoctor(d: DoctorCard) { setDoctor(d); resetWhen(); }
  function pickMode(m: Mode) { setMode(m); resetWhen(); }

  function startOver(keepPatient = false) {
    if (!keepPatient) { setPatient(null); setPq(""); }
    setMode("opd"); setDoctor(null); setDq("");
    resetWhen(); setIsWalkIn(false); setComplaint(""); setDone(null);
  }

  const book = useMutation({
    mutationFn: async () => {
      if (!patient) throw new Error("no-patient");
      const common = {
        patient_id: patient.id,
        chief_complaint: complaint.trim() || undefined,
        is_walk_in: isWalkIn,
      };
      if (mode === "opd") {
        const r = await frontDeskApi.bookOpd({ ...common, session_id: sessionId! });
        return {
          warn: r.overlap_warning,
          msg: tmpl(b.bookedOpd, { token: r.token_number, name: patient.name, doctor: r.doctor_name }),
        };
      }
      const r = await frontDeskApi.bookSlot({ ...common, slot_id: slotId! });
      return {
        warn: r.overlap_warning,
        msg: tmpl(b.bookedTele, {
          name: patient.name,
          doctor: r.appointment.doctor_name,
          time: r.appointment.appointment_time?.slice(0, 5) ?? "",
        }),
      };
    },
    onSuccess: (res) => setDone(res),
  });

  function errorMsg(): string {
    const e = book.error as ApiError | undefined;
    if (!e) return b.bookFailed;
    try { const body = JSON.parse(e.message ?? ""); if (body?.detail) return body.detail; } catch { /* */ }
    return b.bookFailed;
  }

  const canBook = !!patient && !!doctor &&
    (mode === "opd" ? !!sessionId : !!slotId) && !book.isPending;

  // ── Success screen ──
  if (done) {
    return (
      <div className="max-w-lg mx-auto mt-10 text-center space-y-5">
        <span className="h-14 w-14 rounded-full bg-emerald-500/10 flex items-center justify-center mx-auto">
          <CheckCircle2 className="h-7 w-7 text-emerald-600" aria-hidden />
        </span>
        <p className="text-lg font-semibold">{done.msg}</p>
        {done.warn && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-left text-sm text-amber-800">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden />
            <span>{b.overlapWarn}</span>
          </div>
        )}
        <Button onClick={() => startOver(false)} className="w-full">{b.bookAnother}</Button>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <FrontDeskPageHeader title={b.title} subtitle={b.subtitle} />

      {/* Step 1: patient */}
      <Card>
        <CardContent className="p-5">
          <StepHeader n={1} label={b.patientStep} />
          {patient ? (
            <div className="flex items-center justify-between gap-3 rounded-lg border bg-muted/30 p-3">
              <div className="flex items-center gap-2 min-w-0">
                <span className="h-9 w-9 rounded-full bg-violet-500/10 flex items-center justify-center shrink-0">
                  <User className="h-4 w-4 text-violet-600" aria-hidden />
                </span>
                <div className="min-w-0">
                  <p className="text-xs text-muted-foreground">{b.bookingFor}</p>
                  <p className="font-semibold truncate">
                    {patient.name}
                    {patient.phone && <span className="text-muted-foreground font-normal"> · {patient.phone}</span>}
                  </p>
                </div>
              </div>
              <Button variant="ghost" size="sm" onClick={() => { setPatient(null); setPq(""); }}>
                <X className="h-4 w-4 mr-1" aria-hidden />{b.changePatient}
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="relative">
                <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
                <Input className="pl-9" placeholder={b.searchPlaceholder} value={pq} onChange={(e) => setPq(e.target.value)} />
              </div>
              {pq.trim().length < 2 ? (
                <p className="text-xs text-muted-foreground">{b.searchHint}</p>
              ) : searchingPatients ? (
                <div className="space-y-2">{Array.from({ length: 2 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
              ) : patientResults.length === 0 ? (
                <p className="text-sm text-muted-foreground py-3">{b.noResults}</p>
              ) : (
                <div className="space-y-2">
                  {patientResults.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setPatient(p)}
                      className="w-full flex items-center gap-3 rounded-lg border p-3 text-left hover:border-violet-400 hover:bg-violet-50/40 transition-colors"
                    >
                      <span className="h-8 w-8 rounded-full bg-muted flex items-center justify-center shrink-0">
                        <User className="h-4 w-4 text-muted-foreground" aria-hidden />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="font-medium block truncate">{p.name}</span>
                        <span className="text-xs text-muted-foreground">{p.phone ?? "—"}</span>
                      </span>
                      {p.age != null && <Badge variant="secondary">{p.age}{t.frontDesk.patients.yearsAbbr}</Badge>}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Step 2: mode */}
      <Card className={cn(!patient && "opacity-50 pointer-events-none")}>
        <CardContent className="p-5">
          <StepHeader n={2} label={b.modeStep} />
          <div className="inline-flex rounded-lg border bg-muted/40 p-1">
            {(["opd", "tele"] as Mode[]).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => pickMode(m)}
                className={cn(
                  "px-4 py-1.5 rounded-md text-sm font-medium transition-colors",
                  mode === m ? "bg-background shadow-sm text-foreground" : "text-muted-foreground hover:text-foreground",
                )}
                aria-pressed={mode === m}
              >
                {m === "opd" ? b.modeOpd : b.modeTele}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Step 3: doctor */}
      <Card className={cn(!patient && "opacity-50 pointer-events-none")}>
        <CardContent className="p-5">
          <StepHeader n={3} label={b.doctorStep} />
          {doctor ? (
            <div className="flex items-center justify-between gap-3 rounded-lg border bg-muted/30 p-3">
              <div className="flex items-center gap-2 min-w-0">
                <span className="h-9 w-9 rounded-full bg-blue-500/10 flex items-center justify-center shrink-0">
                  <Stethoscope className="h-4 w-4 text-blue-600" aria-hidden />
                </span>
                <div className="min-w-0">
                  <p className="font-semibold truncate">{doctor.name}</p>
                  <p className="text-xs text-muted-foreground truncate">{doctor.specialty} · {doctor.hospital}</p>
                </div>
              </div>
              <Button variant="ghost" size="sm" onClick={() => { setDoctor(null); setDq(""); resetWhen(); }}>
                <X className="h-4 w-4 mr-1" aria-hidden />{b.changePatient}
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="relative">
                <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
                <Input className="pl-9" placeholder={b.doctorPlaceholder} value={dq} onChange={(e) => setDq(e.target.value)} />
              </div>
              {dq.trim().length >= 2 && (
                searchingDoctors ? (
                  <div className="space-y-2">{Array.from({ length: 2 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
                ) : doctorResults.length === 0 ? (
                  <p className="text-sm text-muted-foreground py-3">{b.noDoctors}</p>
                ) : (
                  <div className="space-y-2">
                    {doctorResults.slice(0, 8).map((d) => (
                      <button
                        key={d.id}
                        type="button"
                        onClick={() => pickDoctor(d)}
                        className="w-full flex items-center gap-3 rounded-lg border p-3 text-left hover:border-blue-400 hover:bg-blue-50/40 transition-colors"
                      >
                        <span className="h-8 w-8 rounded-full bg-muted flex items-center justify-center shrink-0">
                          <Stethoscope className="h-4 w-4 text-muted-foreground" aria-hidden />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="font-medium block truncate">{d.name}</span>
                          <span className="text-xs text-muted-foreground truncate">{d.specialty} · {d.hospital}</span>
                        </span>
                      </button>
                    ))}
                  </div>
                )
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Step 4: when */}
      {doctor && (
        <Card>
          <CardContent className="p-5">
            <StepHeader n={4} label={b.whenStep} />

            {mode === "opd" ? (
              <div className="space-y-2">
                <p className="text-sm font-medium mb-1">{b.selectSession}</p>
                {loadingSessions ? (
                  <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
                ) : (sessionsData?.opd_sessions.length ?? 0) === 0 ? (
                  <p className="text-sm text-muted-foreground py-2">{b.noSessions}</p>
                ) : (
                  <div className="grid sm:grid-cols-2 gap-2">
                    {sessionsData!.opd_sessions.map((s: OpdSessionOption) => {
                      const blocked = s.is_full && !isWalkIn;
                      return (
                        <button
                          key={s.id}
                          type="button"
                          disabled={blocked}
                          onClick={() => setSessionId(s.id)}
                          className={cn(
                            "rounded-lg border p-3 text-left transition-colors",
                            sessionId === s.id ? "border-violet-500 bg-violet-50/60 ring-1 ring-violet-300" : "hover:border-violet-300",
                            blocked && "opacity-50 cursor-not-allowed",
                          )}
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-sm">{s.weekday} {s.session_date.slice(5)}</span>
                            {s.is_full
                              ? <Badge variant="destructive">{b.sessionFull}</Badge>
                              : <Badge variant="secondary">{tmpl(b.tokensLeft, { n: s.tokens_remaining })}</Badge>}
                          </div>
                          <p className="text-xs text-muted-foreground mt-1">{s.start_time}–{s.end_time}</p>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-4">
                <div>
                  <p className="text-sm font-medium mb-2">{b.pickDay}</p>
                  {(sessionsData?.teleconsult_days.length ?? 0) === 0 ? (
                    <p className="text-sm text-muted-foreground py-2">{b.noSlots}</p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {sessionsData!.teleconsult_days.map((d: TeleconsultDay) => (
                        <button
                          key={d.date}
                          type="button"
                          onClick={() => { setTeleDay(d.date); setSlotId(null); }}
                          className={cn(
                            "rounded-lg border px-3 py-2 text-sm transition-colors",
                            teleDay === d.date ? "border-violet-500 bg-violet-50/60" : "hover:border-violet-300",
                          )}
                        >
                          <span className="font-medium">{d.weekday} {d.date.slice(5)}</span>
                          <span className="block text-[11px] text-muted-foreground">{tmpl(b.daysFree, { n: d.free_slots })}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {teleDay && (
                  <div>
                    <p className="text-sm font-medium mb-2">{b.selectSlot}</p>
                    {loadingSlots ? (
                      <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10 rounded-lg" />)}</div>
                    ) : slots.filter((s) => s.is_available).length === 0 ? (
                      <p className="text-sm text-muted-foreground py-2">{b.noSlots}</p>
                    ) : (
                      <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                        {slots.filter((s) => s.is_available).map((s) => (
                          <button
                            key={s.id}
                            type="button"
                            onClick={() => setSlotId(s.id)}
                            className={cn(
                              "rounded-lg border py-2 text-sm tabular-nums transition-colors",
                              slotId === s.id ? "border-violet-500 bg-violet-50/60 ring-1 ring-violet-300" : "hover:border-violet-300",
                            )}
                          >
                            {s.start_time.slice(0, 5)}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Walk-in + complaint + confirm */}
            <div className="mt-5 space-y-4 border-t pt-4">
              <label className="flex items-start gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isWalkIn}
                  onChange={(e) => setIsWalkIn(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-input accent-violet-600"
                />
                <span>
                  <span className="text-sm font-medium block">{b.walkInLabel}</span>
                  <span className="text-xs text-muted-foreground">{b.walkInHint}</span>
                </span>
              </label>

              <div className="space-y-1">
                <label className="text-sm font-medium">{b.complaintLabel}</label>
                <Input placeholder={b.complaintPlaceholder} value={complaint} onChange={(e) => setComplaint(e.target.value)} />
              </div>

              {book.isError && (
                <div className="flex items-start gap-2 rounded-lg border border-rose-300 bg-rose-50 p-3 text-sm text-rose-700">
                  <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden />
                  <span>{errorMsg()}</span>
                </div>
              )}

              <Button className="w-full" disabled={!canBook} onClick={() => book.mutate()}>
                {book.isPending
                  ? <><Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />{b.booking}</>
                  : <><CalendarPlus className="h-4 w-4 mr-2" aria-hidden />{b.bookCta}</>}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
