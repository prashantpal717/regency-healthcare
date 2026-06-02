"use client";

/**
 * OpdBookingPanel — token-based OPD booking (M19.9 P2B).
 *
 * The OPD half of the dual-mode public booking flow. Unlike the
 * Teleconsult slot picker (exact time), OPD gives the patient a
 * sequential **token** + a predicted visit time computed from the
 * doctor's rolling-average consultation time.
 *
 * Flow:
 *   1. Pick a day from the doctor's available OPD sessions (chips show
 *      "N of M tokens left"; full days are disabled).
 *   2. Enter name + phone (guest) / nothing extra (signed-in patient).
 *   3. "Get my token" → POST /api/appointments/opd → confirmation card
 *      with the token number + suggested arrival window
 *      (estimated_visit_time ± 15 min).
 *
 * Works for both guests and signed-in patients: a signed-in **patient**
 * (role === "patient" with a patient_id) books under their JWT and skips
 * the identity step; everyone else (guests, or staff like a doctor logged
 * in) uses the guest flow — name + phone + an OTP that verifies the number
 * before the token is issued.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation } from "@tanstack/react-query";
import { CalendarDays, Ticket, Clock, CheckCircle2, Loader2, Stethoscope } from "lucide-react";

import {
  sessionsApi,
  appointmentsApi,
  type OpdSessionOption,
  type OpdBookingResponse,
} from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { GuestBookingFields, type GuestIdentity } from "@/components/doctors/GuestBookingFields";
import { cn } from "@/lib/utils";

/** ISO datetime → "HH:MM" in the appointment's own (UTC-stored) clock.
 *  The backend stores session times as naive wall-clock at UTC tz, so we
 *  read the UTC hours/minutes directly rather than localising (which would
 *  shift a 09:00 IST-intended time). */
function hhmm(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

/** Arrival window = estimated time ± 15 min, as ["HH:MM", "HH:MM"]. */
function arrivalWindow(iso: string): [string, string] {
  const d = new Date(iso);
  const from = new Date(d.getTime() - 15 * 60_000);
  const to = new Date(d.getTime() + 15 * 60_000);
  return [
    `${String(from.getUTCHours()).padStart(2, "0")}:${String(from.getUTCMinutes()).padStart(2, "0")}`,
    `${String(to.getUTCHours()).padStart(2, "0")}:${String(to.getUTCMinutes()).padStart(2, "0")}`,
  ];
}

interface Props {
  doctorId: string;
  doctorName: string;
}

export function OpdBookingPanel({ doctorId, doctorName }: Props) {
  const { t } = useI18n();
  const o = t.appointments.opd;
  // "Signed-in patient" = a patient session specifically. A staff token
  // (doctor/admin) has no patient_id, so it must use the guest flow —
  // otherwise the backend can't resolve a patient and 400s.
  const role = useAppStore((s) => s.role);
  const patientId = useAppStore((s) => s.patientId);
  const isPatient = role === "patient" && !!patientId;

  const [selectedSession, setSelectedSession] = useState<OpdSessionOption | null>(null);
  const [identity, setIdentity] = useState<GuestIdentity | null>(null);
  const [complaint, setComplaint] = useState("");
  const [result, setResult] = useState<OpdBookingResponse | null>(null);

  /** Friendly message from an ApiError (parses the backend's `detail`). */
  function errorMessage(err: unknown): string {
    const e = err as { status?: number; message?: string };
    try {
      const body = JSON.parse(e.message ?? "");
      if (body?.detail && typeof body.detail === "string") return body.detail;
    } catch { /* not JSON */ }
    if (e.status === 409) return o.sessionFull;
    return t.errors.generic;
  }

  const { data, isLoading } = useQuery({
    queryKey: ["public", "doctor-sessions", doctorId],
    queryFn: () => sessionsApi.forDoctor(doctorId),
    staleTime: 30_000,
  });

  const bookable = useMemo(
    () => (data?.opd_sessions ?? []).filter((s) => s.status !== "CLOSED"),
    [data],
  );

  const bookMutation = useMutation({
    mutationFn: () =>
      appointmentsApi.bookOpdToken({
        session_id: selectedSession!.id,
        // Guests send the verified phone + chosen/new patient; patients omit.
        ...(isPatient || !identity ? {} : {
          phone: identity.phone,
          patient_id: identity.patientId,
          new_patient_name: identity.newName,
          new_patient_dob: identity.newDob,
        }),
        chief_complaint: complaint.trim() || undefined,
      }),
    onSuccess: (res) => setResult(res),
  });

  // ── Confirmation card ──────────────────────────────────────────────
  if (result) {
    const [from, to] = arrivalWindow(result.estimated_visit_time);
    return (
      <div className="flex flex-col items-center text-center gap-4 py-6">
        <div className="h-16 w-16 rounded-full bg-emerald-100 flex items-center justify-center">
          <CheckCircle2 className="h-8 w-8 text-emerald-600" aria-hidden />
        </div>
        <h3 className="font-semibold text-lg">{o.tokenConfirmed}</h3>

        {/* Big token number */}
        <div className="rounded-2xl bg-gradient-to-br from-blue-600 to-cyan-500 text-white px-8 py-5 shadow-lg">
          <p className="text-[11px] uppercase tracking-wider opacity-90">{o.yourToken}</p>
          <p className="text-5xl font-bold tabular-nums leading-tight">#{result.token_number}</p>
        </div>

        <div className="text-sm space-y-1">
          <p className="flex items-center justify-center gap-1.5">
            <Clock className="h-4 w-4 text-blue-600" aria-hidden />
            <span className="text-muted-foreground">{o.estimatedTime}:</span>
            <strong className="tabular-nums">{hhmm(result.estimated_visit_time)}</strong>
            <span className="text-muted-foreground">
              {" "}{o.onDate.replace("{date}", result.session_date)}
            </span>
          </p>
          <p className="text-blue-700 font-medium">
            {o.arriveWindow.replace("{from}", from).replace("{to}", to)}
          </p>
          <p className="text-muted-foreground text-xs">
            {o.withDoctor.replace("{doctor}", result.doctor_name)}
          </p>
        </div>

        <p className="text-[11px] text-muted-foreground max-w-xs">
          {o.avgNote.replace("{n}", String(result.avg_consultation_minutes))}
        </p>

        <div className="flex gap-3">
          <Button asChild>
            <Link href="/portal/appointments">{t.appointments.title}</Link>
          </Button>
          <Button
            variant="outline"
            onClick={() => { setResult(null); setSelectedSession(null); setComplaint(""); setIdentity(null); }}
          >
            {o.bookAnother}
          </Button>
        </div>
      </div>
    );
  }

  // ── Booking form ───────────────────────────────────────────────────
  const canSubmit =
    !!selectedSession &&
    !selectedSession.is_full &&
    (isPatient ? true : !!identity?.ready) &&
    !bookMutation.isPending;

  return (
    <div className="space-y-5">
      <p className="text-xs text-muted-foreground flex items-start gap-1.5">
        <Stethoscope className="h-3.5 w-3.5 text-blue-600 shrink-0 mt-0.5" aria-hidden />
        {o.opdHelp}
      </p>

      {/* Day picker */}
      <div>
        <h3 className="font-semibold mb-3 flex items-center gap-2 text-sm">
          <CalendarDays className="h-4 w-4 text-primary" aria-hidden />
          {o.pickDay}
        </h3>
        {isLoading ? (
          <div className="grid grid-cols-3 gap-2">
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-20 rounded-lg" />)}
          </div>
        ) : bookable.length === 0 ? (
          <p className="text-sm text-muted-foreground italic">{o.noSessions}</p>
        ) : (
          <div className="grid grid-cols-3 gap-2">
            {bookable.map((s) => {
              const isSel = selectedSession?.id === s.id;
              const dayNum = s.session_date.slice(-2);
              return (
                <button
                  key={s.id}
                  type="button"
                  disabled={s.is_full}
                  onClick={() => setSelectedSession(s)}
                  className={cn(
                    "rounded-lg border px-2 py-2 text-center transition-all",
                    s.is_full
                      ? "opacity-50 cursor-not-allowed bg-muted"
                      : isSel
                      ? "border-blue-500 ring-1 ring-blue-300 bg-blue-50/70"
                      : "hover:border-blue-400 bg-white",
                  )}
                >
                  <p className="text-[10px] font-semibold text-muted-foreground">{s.weekday}</p>
                  <p className="text-lg font-bold text-blue-600 leading-none">{dayNum}</p>
                  <p className="text-[9px] text-muted-foreground mt-1">{s.start_time}</p>
                  <p className={cn("text-[9px] mt-0.5", s.is_full ? "text-rose-600 font-semibold" : "text-emerald-600")}>
                    {s.is_full
                      ? o.full
                      : o.tokensLeft.replace("{n}", String(s.tokens_remaining)).replace("{total}", String(s.max_capacity))}
                  </p>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Guest identity — verify phone → pick/add patient (hidden for patients) */}
      {!isPatient && selectedSession && (
        <GuestBookingFields onChange={setIdentity} />
      )}

      {/* Chief complaint */}
      {selectedSession && (
        <Textarea
          value={complaint}
          onChange={(e) => setComplaint(e.target.value)}
          placeholder={o.complaint}
          className="resize-none"
          rows={2}
        />
      )}

      {/* CTA */}
      <Button
        className="w-full"
        size="lg"
        disabled={!canSubmit}
        onClick={() => bookMutation.mutate()}
      >
        {bookMutation.isPending
          ? <><Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />{o.booking}</>
          : <><Ticket className="h-4 w-4 mr-2" aria-hidden />{o.getToken}</>}
      </Button>

      {bookMutation.isError && (
        <p className="text-xs text-rose-600 text-center">
          {errorMessage(bookMutation.error)}
        </p>
      )}
    </div>
  );
}
