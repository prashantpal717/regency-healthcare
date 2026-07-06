"use client";

/**
 * ManageBookingFlow — in-chat "cancel / reschedule my appointment" widget.
 *
 * Steps inside the Aria panel:
 *   1. Lookup      — phone (+ optional booking reference) → active bookings.
 *   2. List        — pick one of the patient's active appointments.
 *   3. Cancel      — optional reason, confirm.
 *   4. Reschedule  — reuses the exact session/slot pickers from
 *      `BookingFlow` (the appointment's own `appt_type` decides which one —
 *      an OPD booking can only reschedule onto a new OPD session, a
 *      Teleconsult onto a new slot; there's no mode switch mid-reschedule).
 *   5. Done        — confirmation, with the new token/ETA for OPD.
 *
 * No JWT required — Aria's guest patients have none. The phone number is
 * the identity anchor throughout, same as `BookingFlow`'s booking side.
 */

import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  ClipboardList, ArrowLeft, X, CheckCircle2, Hospital, Video,
} from "lucide-react";

import {
  ariaApi,
  type AriaManagedAppointment, type AriaBookingSlot,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

type Step = "lookup" | "list" | "cancel" | "reschedule" | "done";

interface ManageBookingFlowProps {
  language: string;
  onClose: () => void;
  onDone: (refMessage: string) => void;
}

function todayPlus(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

export function ManageBookingFlow({ language, onClose, onDone }: ManageBookingFlowProps) {
  const { t } = useI18n();
  const m = t.aria.booking.manage;
  const b = t.aria.booking;

  const [step, setStep] = useState<Step>("lookup");
  const [phone, setPhone] = useState("");
  const [reference, setReference] = useState("");
  const [appointments, setAppointments] = useState<AriaManagedAppointment[]>([]);
  const [selected, setSelected] = useState<AriaManagedAppointment | null>(null);
  const [reason, setReason] = useState("");

  // ── Reschedule picker state (mirrors BookingFlow's slots step) ────────
  const [selectedDate, setSelectedDate] = useState(todayPlus(1));
  const [selectedSlot, setSelectedSlot] = useState<AriaBookingSlot | null>(null);
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);

  const lookupMutation = useMutation({
    mutationFn: () =>
      ariaApi.bookingLookup({
        phone: phone.trim(),
        booking_reference: reference.trim() || undefined,
        language,
      }),
    onSuccess: (res) => {
      setAppointments(res.appointments);
      setStep("list");
    },
  });

  const cancelMutation = useMutation({
    mutationFn: () =>
      ariaApi.bookingCancel({
        appointment_id: selected!.id,
        reason: reason.trim() || undefined,
        language,
      }),
  });

  const rescheduleMutation = useMutation({
    mutationFn: () =>
      ariaApi.bookingReschedule({
        appointment_id: selected!.id,
        ...(selected!.appt_type === "opd"
          ? { session_id: selectedSessionId! }
          : { slot_id: selectedSlot!.id }),
        language,
      }),
  });

  const sessionsQuery = useQuery({
    queryKey: ["manage-booking-sessions", selected?.doctor_id],
    queryFn: () => ariaApi.doctorSessions(selected!.doctor_id, 14),
    enabled: step === "reschedule" && selected?.appt_type === "opd",
    staleTime: 30_000,
  });

  const slotsQuery = useQuery({
    queryKey: ["manage-booking-slots", selected?.doctor_id, selectedDate],
    queryFn: () => ariaApi.bookingSlots(selected!.doctor_id, selectedDate),
    enabled: step === "reschedule" && selected?.appt_type === "teleconsult",
    staleTime: 30_000,
  });

  const typeLabel = (t: "opd" | "teleconsult") => (t === "opd" ? b.mode.opd : b.mode.teleconsult);

  return (
    // Phase 4 — dropped `backdrop-blur-md`: at 95% opacity this card was an
    // invisible extra glass layer stacked on `AriaWidget`'s own blur.
    <div className="mx-2 my-1.5 rounded-2xl border border-cyan-300/50 bg-white/95 dark:bg-slate-900/95 shadow-md overflow-hidden animate-in fade-in slide-in-from-bottom-2 duration-400">
      <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 bg-gradient-to-r from-cyan-500/95 via-blue-600/95 to-violet-600/95 text-white">
        <div className="flex items-center gap-1.5 min-w-0">
          <ClipboardList className="h-3 w-3 shrink-0" aria-hidden />
          <p className="font-semibold text-[11px] truncate">{m.title}</p>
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

      <div className="p-2.5 overflow-y-auto" style={{ maxHeight: "min(46vh, 340px)" }}>
        {/* ── Lookup ────────────────────────────────────────────────────── */}
        {step === "lookup" && (
          <div className="space-y-1.5">
            <p className="text-[10px] text-muted-foreground">{m.lookupHint}</p>
            <Input
              placeholder={b.phonePlaceholder}
              value={phone}
              onChange={(e) => setPhone(e.target.value.replace(/[^\d+]/g, ""))}
              inputMode="tel"
              maxLength={15}
              className="h-7 text-[11px]"
            />
            <Input
              placeholder={m.referencePlaceholder}
              value={reference}
              onChange={(e) => setReference(e.target.value)}
              className="h-7 text-[11px]"
            />
            <Button
              size="sm"
              className="w-full h-7 gap-1 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
              disabled={phone.trim().length < 10 || lookupMutation.isPending}
              onClick={() => lookupMutation.mutate()}
            >
              {lookupMutation.isPending ? m.searching : m.findBookings}
            </Button>
            {lookupMutation.isSuccess && appointments.length === 0 && (
              <p className="text-[10px] text-muted-foreground italic pt-1">{m.noBookings}</p>
            )}
            {lookupMutation.isError && (
              <p className="text-[10px] text-red-600">{m.lookupFailed}</p>
            )}
          </div>
        )}

        {/* ── List ──────────────────────────────────────────────────────── */}
        {step === "list" && (
          <div className="space-y-1.5">
            <Button
              variant="ghost" size="sm"
              onClick={() => setStep("lookup")}
              className="h-6 px-1.5 gap-0.5 text-[10px]"
            >
              <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
            </Button>
            {appointments.map((appt) => (
              <div
                key={appt.id}
                className="rounded-lg border border-cyan-200/50 bg-white/70 p-2 space-y-1"
              >
                <div className="flex items-center justify-between gap-1.5">
                  <p className="text-[11px] font-semibold truncate">{appt.doctor_name}</p>
                  <span className="inline-flex items-center gap-0.5 text-[9px] text-cyan-700 shrink-0">
                    {appt.appt_type === "opd"
                      ? <Hospital className="h-2.5 w-2.5" aria-hidden />
                      : <Video className="h-2.5 w-2.5" aria-hidden />}
                    {typeLabel(appt.appt_type)}
                  </span>
                </div>
                <p className="text-[9px] text-muted-foreground">
                  {appt.date} · {appt.time}
                  {appt.booking_reference && ` · ${appt.booking_reference}`}
                </p>
                <div className="flex gap-1 pt-0.5">
                  <Button
                    size="sm" variant="outline"
                    className="h-6 text-[10px] flex-1"
                    onClick={() => { setSelected(appt); setStep("reschedule"); setSelectedSlot(null); setSelectedSessionId(null); }}
                  >
                    {m.reschedule}
                  </Button>
                  <Button
                    size="sm" variant="outline"
                    className="h-6 text-[10px] flex-1 border-rose-300 text-rose-700 hover:bg-rose-50"
                    onClick={() => { setSelected(appt); setStep("cancel"); setReason(""); }}
                  >
                    {m.cancel}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* ── Cancel ────────────────────────────────────────────────────── */}
        {step === "cancel" && selected && (
          <div className="space-y-1.5">
            <Button
              variant="ghost" size="sm"
              onClick={() => setStep("list")}
              className="h-6 px-1.5 gap-0.5 text-[10px]"
            >
              <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
            </Button>
            <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5">
              <p className="text-[11px] font-semibold">{selected.doctor_name}</p>
              <p className="text-[9px] text-muted-foreground">{selected.date} · {selected.time}</p>
            </div>
            <Input
              placeholder={m.reasonPlaceholder}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="h-7 text-[11px]"
            />
            <Button
              size="sm"
              className="w-full h-7 bg-rose-600 hover:bg-rose-700 text-white text-[11px]"
              disabled={cancelMutation.isPending}
              onClick={async () => {
                const res = await cancelMutation.mutateAsync();
                if (res.success) {
                  onDone(res.message);
                  setStep("done");
                }
              }}
            >
              {cancelMutation.isPending ? m.cancelling : m.confirmCancel}
            </Button>
            {cancelMutation.data && !cancelMutation.data.success && (
              <p className="text-[10px] text-red-600 break-words">{cancelMutation.data.message}</p>
            )}
          </div>
        )}

        {/* ── Reschedule ────────────────────────────────────────────────── */}
        {step === "reschedule" && selected && (
          <div className="space-y-1.5">
            <Button
              variant="ghost" size="sm"
              onClick={() => setStep("list")}
              className="h-6 px-1.5 gap-0.5 text-[10px]"
            >
              <ArrowLeft className="h-2.5 w-2.5" aria-hidden /> {b.back}
            </Button>
            <div className="rounded-lg bg-cyan-50 dark:bg-cyan-950/30 px-2 py-1.5">
              <p className="text-[11px] font-semibold">{selected.doctor_name}</p>
              <p className="text-[9px] text-muted-foreground">{m.currently}: {selected.date} · {selected.time}</p>
            </div>

            {selected.appt_type === "opd" ? (
              <>
                <label className="block text-[10px] font-medium">{b.mode.pickSession}</label>
                {sessionsQuery.isLoading && (
                  <div className="space-y-1 pt-1">
                    {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-8 w-full rounded-lg" />)}
                  </div>
                )}
                <div className="space-y-1 pt-0.5">
                  {(sessionsQuery.data?.opd_sessions ?? []).map((session) => {
                    const active = selectedSessionId === session.id;
                    return (
                      <button
                        key={session.id}
                        disabled={session.is_full}
                        onClick={() => setSelectedSessionId(session.id)}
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
                        <span className={cn("text-[9px] shrink-0", active ? "text-white/90" : "text-muted-foreground")}>
                          {session.is_full ? b.mode.sessionFull : `${session.tokens_remaining} ${b.mode.tokensLeft}`}
                        </span>
                      </button>
                    );
                  })}
                </div>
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
                    {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-6 rounded-md" />)}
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
              </>
            )}

            <Button
              size="sm"
              className="w-full h-7 bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 text-[11px]"
              disabled={
                rescheduleMutation.isPending ||
                (selected.appt_type === "opd" ? !selectedSessionId : !selectedSlot)
              }
              onClick={async () => {
                const res = await rescheduleMutation.mutateAsync();
                if (res.success) {
                  onDone(res.message);
                  setStep("done");
                }
              }}
            >
              {rescheduleMutation.isPending ? m.rescheduling : m.confirmReschedule}
            </Button>
            {rescheduleMutation.data && !rescheduleMutation.data.success && (
              <p className="text-[10px] text-red-600 break-words">{rescheduleMutation.data.message}</p>
            )}
          </div>
        )}

        {/* ── Done ──────────────────────────────────────────────────────── */}
        {step === "done" && (
          <div className="text-center py-2 space-y-1.5">
            <CheckCircle2 className="h-9 w-9 text-emerald-500 mx-auto" aria-hidden />
            <p className="text-[12px] font-bold text-emerald-700 dark:text-emerald-400">{m.done}</p>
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
