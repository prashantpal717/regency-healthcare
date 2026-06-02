"use client";

import { useState, useId } from "react";
import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  Star, Clock, MapPin, Languages, IndianRupee, Calendar,
  ChevronLeft, CheckCircle, Loader2, Stethoscope,
  BadgeCheck,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { doctorsApi, appointmentsApi, type Slot } from "@/lib/api";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";
import Link from "next/link";
// M19.9 P2B — OPD token booking panel (dual-mode scheduling).
import { OpdBookingPanel } from "@/components/doctors/OpdBookingPanel";
import { GuestBookingFields, type GuestIdentity } from "@/components/doctors/GuestBookingFields";

// ── Date strip ────────────────────────────────────────────────────────────────
function buildDateStrip(days = 7) {
  return Array.from({ length: days }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() + i);
    return d;
  });
}

const SHORT_DAY = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
const SHORT_MONTH = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

function toISODate(d: Date) {
  return d.toISOString().split("T")[0];
}

// ── Slot time bucket ──────────────────────────────────────────────────────────
function bucket(time: string): "morning" | "afternoon" | "evening" {
  const h = parseInt(time.split(":")[0], 10);
  if (h < 12) return "morning";
  if (h < 17) return "afternoon";
  return "evening";
}

const BUCKET_LABELS = {
  morning: "Morning",
  afternoon: "Afternoon",
  evening: "Evening",
} as const;

// ── Booking step ──────────────────────────────────────────────────────────────
type ApptType = "opd" | "teleconsult";

function SlotPicker({
  doctorId,
  availableDays,
  onSelect,
  selectedSlotId,
}: {
  doctorId: string;
  /** ``Doctor.available_days`` (``["Mon","Wed","Thu"]``). Used to dim and
   *  block non-working dates so the picker doesn't display "Not available"
   *  for dates the doctor was never going to be free on — a common cause
   *  of the "I can't find any slots" UX trap. */
  availableDays: string[];
  onSelect: (slot: Slot, date: string) => void;
  selectedSlotId: string | null;
}) {
  const { t } = useI18n();
  const dates = buildDateStrip(7);
  // Default selection lands on the first date whose weekday name is in
  // ``availableDays``. If the doctor's schedule is empty (legacy seed
  // rows), fall back to "today" so the picker still functions.
  const initialIdx = (() => {
    if (availableDays.length === 0) return 0;
    const idx = dates.findIndex((d) => availableDays.includes(SHORT_DAY[d.getDay()]));
    return idx >= 0 ? idx : 0;
  })();
  const [activeDateIdx, setActiveDateIdx] = useState(initialIdx);
  const activeDate = toISODate(dates[activeDateIdx]);

  const { data: slotGroups = [], isLoading } = useQuery({
    queryKey: ["slots", doctorId, activeDate],
    queryFn: () => doctorsApi.slots(doctorId, activeDate),
    staleTime: 60_000,
  });

  const slots: Slot[] = slotGroups.flatMap((g) => g.slots);
  const buckets = { morning: [] as Slot[], afternoon: [] as Slot[], evening: [] as Slot[] };
  slots.forEach((s) => buckets[bucket(s.start_time)].push(s));

  return (
    <div className="space-y-4">
      {/* Date strip — non-working days are visually muted and disabled
          so the user can only click the dates the doctor actually works. */}
      <div className="flex gap-2 overflow-x-auto pb-1 -mx-1 px-1" role="group" aria-label="Select date">
        {dates.map((d, i) => {
          const dayName = SHORT_DAY[d.getDay()];
          const isWorkDay =
            availableDays.length === 0 || availableDays.includes(dayName);
          return (
            <button
              key={i}
              onClick={() => isWorkDay && setActiveDateIdx(i)}
              disabled={!isWorkDay}
              title={isWorkDay ? undefined : "Doctor not available on this day"}
              className={cn(
                "flex flex-col items-center min-w-[3.5rem] px-2 py-2.5 rounded-xl border text-xs font-medium transition-colors",
                !isWorkDay
                  ? "opacity-40 cursor-not-allowed bg-muted border-dashed"
                  : i === activeDateIdx
                  ? "bg-primary text-primary-foreground border-primary"
                  : "hover:bg-accent border-border text-muted-foreground"
              )}
              aria-pressed={i === activeDateIdx}
              aria-disabled={!isWorkDay}
            >
              <span className="uppercase tracking-wide">{dayName}</span>
              <span className={cn("text-base font-bold mt-0.5", i === activeDateIdx && isWorkDay ? "text-primary-foreground" : "text-foreground")}>
                {d.getDate()}
              </span>
              <span className="text-[10px] opacity-70">{SHORT_MONTH[d.getMonth()]}</span>
            </button>
          );
        })}
      </div>

      {/* Slot grid */}
      {isLoading ? (
        <div className="grid grid-cols-3 gap-2">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-9 rounded-lg" />)}
        </div>
      ) : slots.length === 0 ? (
        <p className="text-sm text-muted-foreground text-center py-4">
          {t.doctors.notAvailable} on this date
        </p>
      ) : (
        (["morning", "afternoon", "evening"] as const).map((bkt) => {
          const bktSlots = buckets[bkt];
          if (bktSlots.length === 0) return null;
          return (
            <div key={bkt}>
              <p className="text-xs text-muted-foreground font-medium mb-2">
                {BUCKET_LABELS[bkt]}
              </p>
              <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                {bktSlots.map((slot) => (
                  <button
                    key={slot.id}
                    disabled={!slot.is_available}
                    onClick={() => onSelect(slot, activeDate)}
                    className={cn(
                      "text-xs py-2 rounded-lg border font-medium transition-colors",
                      !slot.is_available
                        ? "opacity-40 cursor-not-allowed bg-muted"
                        : slot.id === selectedSlotId
                        ? "bg-primary text-primary-foreground border-primary"
                        : "hover:bg-accent border-border"
                    )}
                    aria-pressed={slot.id === selectedSlotId}
                    aria-disabled={!slot.is_available}
                  >
                    {slot.start_time.slice(0, 5)}
                  </button>
                ))}
              </div>
            </div>
          );
        })
      )}
    </div>
  );
}

// ── Booking form ──────────────────────────────────────────────────────────────
function BookingSection({ doctorId, doctorName, fee, availableDays }: {
  doctorId: string;
  doctorName: string;
  fee: number;
  availableDays: string[];
}) {
  const { t } = useI18n();
  const router = useRouter();
  const { toast } = useToast();
  // "Signed-in patient" only — a staff token (doctor/admin) has no
  // patient_id and must use the guest flow (name + phone + OTP).
  const role = useAppStore((s) => s.role);
  const patientId = useAppStore((s) => s.patientId);
  const isPatient = role === "patient" && !!patientId;
  const complaintId = useId();
  // Guest identity (Teleconsult) — verified phone + chosen/new patient.
  const [guestIdentity, setGuestIdentity] = useState<GuestIdentity | null>(null);

  // M19.9 P2B — dual-mode tab: OPD (token queue) vs Teleconsult (fixed slot).
  const [mode, setMode] = useState<"opd" | "teleconsult">("opd");

  const [selectedSlot, setSelectedSlot] = useState<Slot | null>(null);
  const [selectedDate, setSelectedDate] = useState<string>("");
  // Teleconsult tab always books a teleconsult-type appointment; the OPD
  // tab uses the separate token flow (OpdBookingPanel), so this is fixed.
  const apptType: ApptType = "teleconsult";
  const [complaint, setComplaint] = useState("");
  const [booked, setBooked] = useState(false);

  /** Friendly message from an ApiError (parses the backend's `detail`). */
  function bookingError(err: unknown): string {
    const e = err as { message?: string };
    try {
      const body = JSON.parse(e.message ?? "");
      if (body?.detail && typeof body.detail === "string") return body.detail;
    } catch { /* not JSON */ }
    return err instanceof Error && err.message ? err.message : t.errors.generic;
  }

  const onBookError = (err: unknown) => {
    const message = bookingError(err);
    toast({
      title: "Could not book appointment",
      description: message.length > 200 ? message.slice(0, 200) + "…" : message,
      variant: "destructive",
    });
  };

  // Signed-in patient → caregiver-aware authed booking.
  const bookMutation = useMutation({
    mutationFn: () =>
      appointmentsApi.book({
        slot_id: selectedSlot!.id,
        type: apptType,
        chief_complaint: complaint || undefined,
      }),
    onSuccess: () => setBooked(true),
    onError: onBookError,
  });

  // Guest (or staff) → OTP-verified identity slot booking.
  const guestBookMutation = useMutation({
    mutationFn: () =>
      appointmentsApi.bookSlotGuest({
        slot_id: selectedSlot!.id,
        phone: guestIdentity?.phone,
        patient_id: guestIdentity?.patientId,
        new_patient_name: guestIdentity?.newName,
        new_patient_dob: guestIdentity?.newDob,
        chief_complaint: complaint || undefined,
      }),
    onSuccess: () => setBooked(true),
    onError: onBookError,
  });

  const guestCanBook =
    !!selectedSlot && !!guestIdentity?.ready && !guestBookMutation.isPending;

  if (booked) {
    return (
      <div className="flex flex-col items-center text-center gap-4 py-8">
        <div className="h-16 w-16 rounded-full bg-green-100 flex items-center justify-center">
          <CheckCircle className="h-8 w-8 text-green-600" aria-hidden />
        </div>
        <div>
          <h3 className="font-semibold text-lg">Appointment Confirmed!</h3>
          <p className="text-sm text-muted-foreground mt-1">
            {t.appointments.bookedFor} <strong>{doctorName}</strong>{" "}
            {t.appointments.at}{" "}
            <strong>{selectedDate}, {selectedSlot?.start_time.slice(0, 5)}</strong>
          </p>
        </div>
        <div className="flex gap-3">
          <Button asChild>
            <Link href="/portal/appointments">{t.appointments.title}</Link>
          </Button>
          <Button variant="outline" onClick={() => { setBooked(false); setSelectedSlot(null); }}>
            Book another
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* M19.9 P2B — mode tabs: in-person OPD (token) vs Teleconsult (slot) */}
      <div className="inline-flex w-full rounded-lg border bg-muted/40 p-1">
        {(["opd", "teleconsult"] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setMode(m)}
            className={cn(
              "flex-1 px-3 py-2 rounded-md text-sm font-medium transition-colors",
              mode === m
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
            aria-pressed={mode === m}
          >
            {m === "opd" ? t.appointments.opd.tabOpd : t.appointments.opd.tabTele}
          </button>
        ))}
      </div>

      {/* OPD token flow */}
      {mode === "opd" && (
        <OpdBookingPanel doctorId={doctorId} doctorName={doctorName} />
      )}

      {/* Teleconsult slot flow (existing) */}
      {mode === "teleconsult" && (
      <>
      <p className="text-xs text-muted-foreground">{t.appointments.opd.teleHelp}</p>
      {/* Slot picker */}
      <div>
        <h3 className="font-semibold mb-3 flex items-center gap-2">
          <Calendar className="h-4 w-4 text-primary" aria-hidden />
          {t.appointments.selectDate} &amp; {t.appointments.selectTime}
        </h3>
        <SlotPicker
          doctorId={doctorId}
          availableDays={availableDays}
          onSelect={(slot, date) => { setSelectedSlot(slot); setSelectedDate(date); }}
          selectedSlotId={selectedSlot?.id ?? null}
        />
      </div>

      {/* Selected slot summary */}
      {selectedSlot && (
        <div className="flex items-center gap-2 rounded-lg bg-primary/5 border border-primary/20 px-4 py-2.5 text-sm">
          <CheckCircle className="h-4 w-4 text-primary" aria-hidden />
          <span>
            <strong>{selectedDate}</strong> at <strong>{selectedSlot.start_time.slice(0, 5)}</strong>
          </span>
        </div>
      )}

      {/* Guest details — verify phone → pick/add patient (same as OPD). */}
      {!isPatient && selectedSlot && (
        <GuestBookingFields onChange={setGuestIdentity} />
      )}

      {/* Reason for visit — identical treatment to the OPD tab. */}
      <Textarea
        id={complaintId}
        value={complaint}
        onChange={(e) => setComplaint(e.target.value)}
        placeholder={t.appointments.opd.complaint}
        className="resize-none"
        rows={2}
      />

      {/* Fee summary */}
      <div className="flex items-center justify-between text-sm py-3 border-t">
        <span className="text-muted-foreground">{t.doctors.consultationFee}</span>
        <span className="font-semibold flex items-center gap-0.5">
          <IndianRupee className="h-3.5 w-3.5" aria-hidden />
          {fee} <span className="text-xs font-normal text-muted-foreground ml-1">{t.common.perVisit}</span>
        </span>
      </div>

      {/* CTA — patient confirms directly; guest confirms after verifying. */}
      {isPatient ? (
        <Button
          className="w-full"
          size="lg"
          disabled={!selectedSlot || bookMutation.isPending}
          onClick={() => bookMutation.mutate()}
        >
          {bookMutation.isPending && (
            <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
          )}
          {t.appointments.confirmBooking}
        </Button>
      ) : (
        <Button
          className="w-full"
          size="lg"
          disabled={!guestCanBook}
          onClick={() => guestBookMutation.mutate()}
        >
          {guestBookMutation.isPending && (
            <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
          )}
          {t.appointments.confirmBooking}
        </Button>
      )}
      </>
      )}
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function DoctorDetailPage() {
  const { t, isHindi } = useI18n();
  const { id } = useParams<{ id: string }>();

  const { data: doctor, isLoading, isError } = useQuery({
    queryKey: ["doctor", id],
    queryFn: () => doctorsApi.get(id),
    staleTime: 60_000,
  });

  if (isLoading) {
    return (
      <div className="max-w-4xl mx-auto px-4 py-10 space-y-4">
        <Skeleton className="h-10 w-48" />
        <Skeleton className="h-64 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }

  if (isError || !doctor) {
    return (
      <div className="max-w-4xl mx-auto px-4 py-10 text-center">
        <p className="text-destructive">{t.errors.notFound}</p>
        <Button variant="link" asChild className="mt-2">
          <Link href="/doctors">
            <ChevronLeft className="h-4 w-4 mr-1" aria-hidden />
            Back to doctors
          </Link>
        </Button>
      </div>
    );
  }

  const initials = doctor.name.split(" ").map((n) => n[0]).slice(0, 2).join("").toUpperCase();

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      {/* Back */}
      <Button variant="ghost" size="sm" className="mb-6 -ml-2 gap-1" asChild>
        <Link href="/doctors">
          <ChevronLeft className="h-4 w-4" aria-hidden />
          {t.common.back}
        </Link>
      </Button>

      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        {/* Left: Profile */}
        <div className="space-y-5">
          {/* Header card */}
          <Card>
            <CardContent className="p-6">
              <div className="flex gap-5">
                <Avatar className="h-20 w-20 shrink-0 rounded-2xl">
                  {doctor.image_url && <AvatarImage src={doctor.image_url} alt={doctor.name} />}
                  <AvatarFallback className="rounded-2xl bg-primary/10 text-primary font-bold text-2xl">
                    {initials}
                  </AvatarFallback>
                </Avatar>

                <div className="flex-1 min-w-0">
                  <h1 className="text-xl font-bold leading-tight">{doctor.name}</h1>
                  <p className="text-primary font-medium mt-0.5">
                    {isHindi ? doctor.specialty_hi : doctor.specialty}
                  </p>

                  <div className="flex flex-wrap gap-3 mt-3 text-sm text-muted-foreground">
                    <span className="flex items-center gap-1">
                      <Star className="h-4 w-4 fill-amber-400 text-amber-400" aria-hidden />
                      <strong className="text-foreground">{doctor.rating}</strong>
                      &nbsp;({doctor.review_count} {t.doctors.reviews})
                    </span>
                    <span className="flex items-center gap-1">
                      <Clock className="h-4 w-4" aria-hidden />
                      {doctor.experience_years} {t.common.years}
                    </span>
                    <span className="flex items-center gap-1">
                      <MapPin className="h-4 w-4" aria-hidden />
                      {doctor.hospital}, {doctor.city}
                    </span>
                  </div>

                  {doctor.languages.length > 0 && (
                    <div className="flex items-center gap-1.5 mt-2 text-sm text-muted-foreground">
                      <Languages className="h-3.5 w-3.5" aria-hidden />
                      {doctor.languages.join(", ")}
                    </div>
                  )}
                </div>
              </div>

              {/* Qualifications + state medical council registration.
                  Both render as chips because they carry the same kind of
                  credentialing weight to a patient deciding whom to book. */}
              {(doctor.qualifications?.length > 0 || doctor.registration_number) && (
                <div className="flex flex-wrap items-center gap-1.5 mt-4 pt-4 border-t">
                  {doctor.qualifications.map((q) => (
                    <Badge key={q} variant="secondary">{q}</Badge>
                  ))}
                  {doctor.registration_number && (
                    <Badge
                      variant="outline"
                      className="gap-1 border-primary/30 text-primary"
                      title="State Medical Council Registration"
                    >
                      <BadgeCheck className="h-3.5 w-3.5" aria-hidden />
                      Reg. #{doctor.registration_number}
                    </Badge>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Bio */}
          {doctor.bio && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Stethoscope className="h-4 w-4 text-primary" aria-hidden />
                  About
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted-foreground leading-relaxed">{doctor.bio}</p>
              </CardContent>
            </Card>
          )}

          {/* Available days */}
          {doctor.available_days?.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Calendar className="h-4 w-4 text-primary" aria-hidden />
                  {t.doctors.availableDays}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex flex-wrap gap-2">
                  {doctor.available_days.map((day) => (
                    <Badge key={day} variant="outline">{day}</Badge>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>

        {/* Right: Booking */}
        <div>
          <Card id="book" className="sticky top-20">
            <CardHeader className="pb-4">
              <CardTitle className="text-base">{t.common.bookNow}</CardTitle>
            </CardHeader>
            <CardContent>
              <BookingSection
                doctorId={id}
                doctorName={doctor.name}
                fee={doctor.consultation_fee}
                availableDays={doctor.available_days}
              />
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
