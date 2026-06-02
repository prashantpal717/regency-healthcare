"use client";

/**
 * In-portal booking flow at `/portal/appointments/new`.
 *
 * Three-step wizard for a signed-in patient:
 *   1. Pick a **specialty** — grid of icon-themed chips driven by the
 *      same `getSpecialtyTheme()` registry used elsewhere.
 *   2. Pick a **doctor** — list filtered by the chosen specialty.
 *   3. Pick a **slot** + add chief complaint + confirm. POSTs
 *      `/api/appointments` (patient_id and doctor_id derived server-side
 *      from the JWT + the slot row).
 *
 * The same hospital + specialty + slot pickers as the public booking flow,
 * but rendered inside `PatientShell` so the breadcrumb and sidebar stay
 * intact and the user never leaves the authenticated context.
 */

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight, ArrowLeft, Calendar, Loader2, CheckCircle, MapPin, Clock,
  Star, Stethoscope, Search,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useToast } from "@/lib/hooks/useToast";
import {
  specialtiesApi, doctorsApi, appointmentsApi,
  type Specialty, type DoctorCard, type Slot,
} from "@/lib/api";
import {
  SpecialtyIconChip, getSpecialtyTheme,
} from "@/components/specialty/SpecialtyIcon";
// M19.9-FIX6 — token-based OPD booking reuses the public panel (it detects a
// signed-in patient and books under the JWT, caregiver X-Acting-For aware).
import { OpdBookingPanel } from "@/components/doctors/OpdBookingPanel";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { cn } from "@/lib/utils";

type ApptType = "opd" | "teleconsult";
type Step = 1 | 2 | 3;

// ── Date helpers (kept inline — no need for a shared utility) ─────────────
const SHORT_DAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const SHORT_MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function buildDateStrip(days = 7) {
  return Array.from({ length: days }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() + i);
    return d;
  });
}
function toISODate(d: Date) {
  return d.toISOString().split("T")[0];
}
function timeBucket(time: string): "morning" | "afternoon" | "evening" {
  const h = parseInt(time.split(":")[0], 10);
  if (h < 12) return "morning";
  if (h < 17) return "afternoon";
  return "evening";
}
const BUCKET_LABELS = { morning: "Morning", afternoon: "Afternoon", evening: "Evening" } as const;

// ── Page ───────────────────────────────────────────────────────────────────

export default function NewAppointmentPage() {
  const { t, isHindi } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const { toast } = useToast();

  const [step, setStep] = useState<Step>(1);
  const [specialty, setSpecialty] = useState<Specialty | null>(null);
  const [doctor, setDoctor] = useState<DoctorCard | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [slotDate, setSlotDate] = useState<string>("");
  const [apptType, setApptType] = useState<ApptType>("opd");
  const [complaint, setComplaint] = useState("");
  const [confirmed, setConfirmed] = useState<{ doctor: string; date: string; time: string } | null>(null);

  const bookMutation = useMutation({
    mutationFn: () => appointmentsApi.book({
      slot_id: slot!.id,
      type: apptType,
      chief_complaint: complaint.trim() || undefined,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["portal", "appointments"] });
      qc.invalidateQueries({ queryKey: ["portal", "dashboard"] });
      setConfirmed({
        doctor: doctor!.name,
        date: slotDate,
        time: slot!.start_time.slice(0, 5),
      });
      toast({
        title: t.portal.toasts.apptBooked,
        description: `${doctor!.name} · ${slotDate} · ${slot!.start_time.slice(0, 5)}`,
      });
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error && err.message ? err.message : t.errors.generic;
      toast({
        title: t.portal.toasts.apptBookFailed,
        description: msg.length > 200 ? msg.slice(0, 200) + "…" : msg,
        variant: "destructive",
      });
    },
  });

  if (!isAuthenticated) return null;

  // ── Confirmation screen ─────────────────────────────────────────────────
  if (confirmed) {
    return (
      <div className="max-w-2xl mx-auto py-12 text-center space-y-5">
        <div className="h-20 w-20 rounded-full bg-emerald-500/10 ring-1 ring-emerald-500/30 mx-auto flex items-center justify-center motion-safe:animate-in motion-safe:zoom-in-50 motion-safe:duration-500">
          <CheckCircle className="h-10 w-10 text-emerald-600" aria-hidden />
        </div>
        <div>
          <h1 className="text-2xl font-bold tracking-tight">{t.portal.booking.confirmedTitle}</h1>
          <p className="text-muted-foreground mt-2">
            {t.portal.booking.confirmedSlotPrefix}{" "}
            <strong className="text-foreground">{confirmed.doctor}</strong>{" "}
            {t.portal.booking.confirmedIsBookedFor}{" "}
            <strong className="text-foreground">{confirmed.date}</strong>{" · "}
            <strong className="text-foreground">{confirmed.time}</strong>.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
          <Button asChild>
            <Link href="/portal/appointments">{t.portal.booking.viewMyAppts}</Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/portal">{t.portal.booking.backToDashboard}</Link>
          </Button>
        </div>
      </div>
    );
  }

  // ── Stepper + content ──────────────────────────────────────────────────
  return (
    <div className="space-y-6">
      {/* Page header */}
      <div>
        <p className="text-[11px] font-semibold tracking-[0.15em] uppercase text-blue-600/80 mb-1">
          {t.portal.booking.eyebrow}
        </p>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">{t.portal.bookAppointment}</h1>
        <p className="text-sm text-muted-foreground mt-1">{t.portal.booking.subtitle}</p>
      </div>

      <Stepper step={step} labels={t.portal.booking} />

      {step === 1 && (
        <SpecialtyStep
          onPick={(s) => { setSpecialty(s); setStep(2); }}
          isHindi={isHindi}
        />
      )}

      {step === 2 && specialty && (
        <DoctorStep
          specialty={specialty}
          onBack={() => setStep(1)}
          onPick={(d) => { setDoctor(d); setStep(3); }}
          isHindi={isHindi}
        />
      )}

      {step === 3 && doctor && (
        <SlotStep
          doctor={doctor}
          slot={slot}
          slotDate={slotDate}
          apptType={apptType}
          complaint={complaint}
          isPending={bookMutation.isPending}
          onBack={() => setStep(2)}
          onSlot={(s, date) => { setSlot(s); setSlotDate(date); }}
          onType={setApptType}
          onComplaint={setComplaint}
          onConfirm={() => bookMutation.mutate()}
        />
      )}
    </div>
  );
}

// ── Stepper ─────────────────────────────────────────────────────────────────

function Stepper({ step, labels }: { step: Step; labels: { stepSpecialty: string; stepDoctor: string; stepSlot: string } }) {
  const steps: { num: Step; label: string }[] = [
    { num: 1, label: labels.stepSpecialty },
    { num: 2, label: labels.stepDoctor },
    { num: 3, label: labels.stepSlot },
  ];
  return (
    <ol className="flex items-center gap-2 sm:gap-3" aria-label="Booking progress">
      {steps.map(({ num, label }, i) => {
        const done = step > num;
        const active = step === num;
        return (
          <li key={num} className="flex items-center gap-2 sm:gap-3 flex-1">
            <div
              className={cn(
                "h-7 w-7 rounded-full flex items-center justify-center text-xs font-bold shrink-0 transition-colors",
                done && "bg-emerald-500 text-white",
                active && "bg-blue-600 text-white shadow-md shadow-blue-500/30",
                !done && !active && "bg-muted text-muted-foreground",
              )}
              aria-current={active ? "step" : undefined}
            >
              {done ? <CheckCircle className="h-3.5 w-3.5" aria-hidden /> : num}
            </div>
            <span className={cn(
              "text-xs sm:text-sm font-medium",
              active ? "text-foreground" : "text-muted-foreground",
            )}>
              {label}
            </span>
            {i < steps.length - 1 && (
              <span aria-hidden className={cn(
                "flex-1 h-px transition-colors",
                done ? "bg-emerald-500/50" : "bg-border",
              )} />
            )}
          </li>
        );
      })}
    </ol>
  );
}

// ── Step 1: specialty ───────────────────────────────────────────────────────

function SpecialtyStep({ onPick, isHindi }: { onPick: (s: Specialty) => void; isHindi: boolean }) {
  const { t } = useI18n();
  const { data: specialties = [], isLoading } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <div>
      <h2 className="text-base font-semibold mb-3">{t.portal.booking.chooseSpecialty}</h2>
      {isLoading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-32 rounded-2xl" />)}
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
          {specialties.map((spec, i) => {
            const theme = getSpecialtyTheme(spec.name);
            return (
              <button
                key={spec.id}
                type="button"
                onClick={() => onPick(spec)}
                className={cn(
                  "group relative h-32 rounded-2xl border bg-card text-center p-4 flex flex-col items-center justify-center gap-2",
                  "transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:ring-2",
                  theme.ring, theme.glow,
                  "animate-in fade-in slide-in-from-bottom-3 duration-700",
                )}
                style={{ animationDelay: `${30 * i}ms` }}
              >
                <div aria-hidden className={cn(
                  "absolute inset-0 rounded-2xl bg-gradient-to-br opacity-30 group-hover:opacity-70 transition-opacity duration-500",
                  theme.bg,
                )} />
                <SpecialtyIconChip name={spec.name} size="sm" className="relative z-10" />
                <p className="relative text-xs font-bold leading-tight">{isHindi ? spec.name_hi : spec.name}</p>
                <p className="relative text-[10px] text-muted-foreground">
                  {spec.doctor_count} {t.portal.booking.doctorsLabel}
                </p>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── Step 2: doctor ─────────────────────────────────────────────────────────

function DoctorStep({
  specialty, onBack, onPick, isHindi,
}: { specialty: Specialty; onBack: () => void; onPick: (d: DoctorCard) => void; isHindi: boolean }) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const { data: doctors = [], isLoading } = useQuery({
    queryKey: ["doctors", specialty.name],
    queryFn: () => doctorsApi.list({ specialty: specialty.name }),
    staleTime: 60_000,
  });

  const filtered = useMemo(
    () => doctors.filter((d) => d.name.toLowerCase().includes(query.toLowerCase().trim())),
    [doctors, query],
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2">
            <ArrowLeft className="h-4 w-4 mr-1" aria-hidden /> {t.portal.booking.back}
          </Button>
          <Badge variant="secondary" className="gap-1">
            <Stethoscope className="h-3 w-3" aria-hidden />
            {isHindi ? specialty.name_hi : specialty.name}
          </Badge>
        </div>
        <div className="relative w-full sm:w-64">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t.portal.booking.filterByName}
            className="pl-9 h-10"
          />
        </div>
      </div>

      {isLoading ? (
        <div className="grid sm:grid-cols-2 gap-3">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-32 rounded-xl" />)}
        </div>
      ) : filtered.length === 0 ? (
        <p className="text-sm text-muted-foreground text-center py-12">
          {t.portal.booking.noDoctorsMatch}
        </p>
      ) : (
        <div className="grid sm:grid-cols-2 gap-3">
          {filtered.map((d, i) => {
            const initials = d.name.replace(/^Dr\.?\s+/i, "").split(" ").map((n) => n[0]).slice(0, 2).join("").toUpperCase();
            return (
              <button
                key={d.id}
                type="button"
                onClick={() => onPick(d)}
                className="group text-left animate-in fade-in slide-in-from-bottom-3 duration-700"
                style={{ animationDelay: `${50 * i}ms` }}
              >
                <Card className="hover:border-blue-500/40 hover:shadow-md hover:-translate-y-0.5 transition-all">
                  <CardContent className="p-4 flex gap-3">
                    <Avatar className="h-14 w-14 rounded-2xl ring-2 ring-blue-500/20 shrink-0">
                      <AvatarFallback className="rounded-2xl bg-gradient-to-br from-blue-500/15 to-blue-600/15 text-blue-700 font-bold">
                        {initials}
                      </AvatarFallback>
                    </Avatar>
                    <div className="flex-1 min-w-0">
                      <p className="font-bold text-sm leading-tight truncate">{d.name}</p>
                      <p className="text-xs text-blue-700 font-medium mt-0.5 truncate">
                        {isHindi ? d.specialty_hi : d.specialty}
                      </p>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 mt-2 text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1">
                          <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden />
                          <span className="font-bold text-foreground tabular-nums">{d.rating}</span>
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" aria-hidden /> {d.experience_years}y
                        </span>
                        <span className="inline-flex items-center gap-1 truncate">
                          <MapPin className="h-3 w-3" aria-hidden /> {d.city}
                        </span>
                      </div>
                    </div>
                    <ArrowRight className="h-4 w-4 text-muted-foreground self-center shrink-0 group-hover:translate-x-0.5 group-hover:text-blue-600 transition-all" aria-hidden />
                  </CardContent>
                </Card>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── Step 3: slot + confirm ─────────────────────────────────────────────────

function SlotStep({
  doctor, slot, slotDate, apptType, complaint, isPending,
  onBack, onSlot, onType, onComplaint, onConfirm,
}: {
  doctor: DoctorCard;
  slot: Slot | null;
  slotDate: string;
  apptType: ApptType;
  complaint: string;
  isPending: boolean;
  onBack: () => void;
  onSlot: (s: Slot, date: string) => void;
  onType: (t: ApptType) => void;
  onComplaint: (s: string) => void;
  onConfirm: () => void;
}) {
  const { t } = useI18n();
  const dates = buildDateStrip(7);
  // Snap to the first date the doctor actually works — otherwise the
  // picker defaults to "today" which is often a non-working day and looks
  // like a broken booking flow. ``doctor.available_days`` is already on
  // the chosen doctor card from the previous step.
  const availableDays = doctor.available_days ?? [];
  const initialIdx = (() => {
    if (availableDays.length === 0) return 0;
    const idx = dates.findIndex((d) => availableDays.includes(SHORT_DAY[d.getDay()]));
    return idx >= 0 ? idx : 0;
  })();
  const [activeDateIdx, setActiveDateIdx] = useState(initialIdx);
  const activeDate = toISODate(dates[activeDateIdx]);

  const { data: slotGroups = [], isLoading } = useQuery({
    queryKey: ["slots", doctor.id, activeDate],
    queryFn: () => doctorsApi.slots(doctor.id, activeDate),
    staleTime: 60_000,
  });

  const slots = slotGroups.flatMap((g) => g.slots);
  const buckets: Record<"morning" | "afternoon" | "evening", Slot[]> = {
    morning: [], afternoon: [], evening: [],
  };
  slots.forEach((s) => buckets[timeBucket(s.start_time)].push(s));

  return (
    <div className="space-y-5">
      {/* Header: back + doctor */}
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2">
          <ArrowLeft className="h-4 w-4 mr-1" aria-hidden /> {t.portal.booking.back}
        </Button>
        <p className="text-sm font-semibold">{doctor.name}</p>
      </div>

      {/* Appointment type — drives which booking flow shows below. */}
      <div>
        <p className="text-sm font-medium mb-2">{t.portal.booking.apptType}</p>
        <div className="flex gap-2 max-w-md">
          {(["opd", "teleconsult"] as ApptType[]).map((typ) => (
            <button
              key={typ}
              onClick={() => onType(typ)}
              className={cn(
                "flex-1 py-2.5 rounded-lg border text-sm font-medium transition-colors",
                apptType === typ
                  ? "bg-blue-600 text-white border-blue-600"
                  : "hover:bg-accent border-border",
              )}
              aria-pressed={apptType === typ}
            >
              {typ === "opd" ? t.portal.booking.inPerson : t.portal.booking.teleconsult}
            </button>
          ))}
        </div>
      </div>

      {/* OPD → token flow (self-contained panel, books under the JWT). */}
      {apptType === "opd" && (
        <OpdBookingPanel doctorId={doctor.id} doctorName={doctor.name} />
      )}

      {/* Teleconsult → existing slot picker + confirm. */}
      {apptType === "teleconsult" && (
      <div className="grid lg:grid-cols-[1fr_320px] gap-6">
      {/* Left: pickers */}
      <div className="space-y-5">
        {/* Date strip — non-working days are dimmed and unclickable so the
            user only ever picks dates the doctor actually works. */}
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
                    ? "bg-blue-600 text-white border-blue-600 shadow-md shadow-blue-500/30"
                    : "hover:bg-accent border-border text-muted-foreground",
                )}
                aria-pressed={i === activeDateIdx}
                aria-disabled={!isWorkDay}
              >
                <span className="uppercase tracking-wide">{dayName}</span>
                <span className={cn("text-base font-bold mt-0.5", i === activeDateIdx && isWorkDay ? "text-white" : "text-foreground")}>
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
            {t.portal.booking.noSlots}
          </p>
        ) : (
          (["morning", "afternoon", "evening"] as const).map((bkt) => {
            const list = buckets[bkt];
            if (list.length === 0) return null;
            return (
              <div key={bkt}>
                <p className="text-xs text-muted-foreground font-medium mb-2">{BUCKET_LABELS[bkt]}</p>
                <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                  {list.map((s) => (
                    <button
                      key={s.id}
                      disabled={!s.is_available}
                      onClick={() => onSlot(s, activeDate)}
                      className={cn(
                        "text-xs py-2 rounded-lg border font-medium transition-colors",
                        !s.is_available
                          ? "opacity-40 cursor-not-allowed bg-muted"
                          : s.id === slot?.id
                          ? "bg-blue-600 text-white border-blue-600"
                          : "hover:bg-accent border-border",
                      )}
                      aria-pressed={s.id === slot?.id}
                    >
                      {s.start_time.slice(0, 5)}
                    </button>
                  ))}
                </div>
              </div>
            );
          })
        )}

        {/* Chief complaint */}
        <div>
          <label htmlFor="complaint" className="text-sm font-medium">
            {t.portal.booking.chiefComplaint} <span className="text-muted-foreground font-normal">{t.portal.booking.complaintOptional}</span>
          </label>
          <Textarea
            id="complaint"
            value={complaint}
            onChange={(e) => onComplaint(e.target.value)}
            placeholder={t.portal.booking.complaintPlaceholder}
            className="mt-1.5 resize-none"
            rows={3}
          />
        </div>
      </div>

      {/* Right: summary + confirm */}
      <div>
        <Card className="lg:sticky lg:top-24">
          <CardContent className="p-5 space-y-3">
            <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
              {t.portal.booking.summary}
            </p>
            <div className="space-y-1.5 text-sm">
              <SummaryRow label={t.portal.booking.stepDoctor} value={doctor.name} />
              <SummaryRow label={t.appointments.bookedFor} value={`${doctor.hospital}, ${doctor.city}`} />
              {slot ? (
                <>
                  <SummaryRow label={t.appointments.selectDate} value={slotDate} />
                  <SummaryRow label={t.appointments.selectTime} value={slot.start_time.slice(0, 5)} />
                </>
              ) : (
                <p className="text-xs text-muted-foreground italic pt-1">
                  {t.portal.booking.pickSlotHint}
                </p>
              )}
              <SummaryRow
                label={t.portal.booking.apptType}
                value={apptType === "opd" ? t.portal.booking.inPerson : t.portal.booking.teleconsult}
              />
              <SummaryRow label={t.doctors.consultationFee} value={`₹${doctor.consultation_fee}`} />
            </div>

            <Button
              className="w-full mt-2"
              size="lg"
              disabled={!slot || isPending}
              onClick={onConfirm}
            >
              {isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
              <Calendar className="h-4 w-4 mr-2" aria-hidden />
              {t.portal.booking.confirmBooking}
            </Button>
          </CardContent>
        </Card>
      </div>
      </div>
      )}
    </div>
  );
}

function SummaryRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-3 text-xs">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium text-foreground text-right truncate">{value}</span>
    </div>
  );
}
