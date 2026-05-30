"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Calendar, Clock, MapPin, X, Loader2 } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { appointmentsApi, type AppointmentSummary } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatTime } from "@/lib/utils/format";
import { useToast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";
import { PortalEmptyState } from "@/components/patient/PortalEmptyState";
import { PortalPageHero } from "@/components/patient/PortalPageHero";

type Tab = "upcoming" | "past" | "cancelled";

/** OPD ETA (ISO datetime, stored at UTC wall-clock) → "HH:MM". Reads UTC
 *  parts directly so a 09:00-intended time doesn't shift by locale. */
function formatOpdEta(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

// OPD token statuses that count as "upcoming" alongside Teleconsult "confirmed".
const UPCOMING_STATUSES = new Set(["confirmed", "waiting", "in_consultation"]);

const STATUS_VARIANT: Record<AppointmentSummary["status"], "default" | "secondary" | "destructive" | "success"> = {
  confirmed: "default",
  completed: "success",
  cancelled: "destructive",
  no_show: "secondary",
  // M19.9 P2B — OPD token-queue statuses
  waiting: "default",
  in_consultation: "success",
};

function AppointmentCard({ apt, onCancel, cancelling }: {
  apt: AppointmentSummary;
  onCancel?: () => void;
  cancelling?: boolean;
}) {
  const { t } = useI18n();

  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-start gap-4">
          <div className="h-10 w-10 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
            <Calendar className="h-5 w-5 text-primary" aria-hidden />
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div>
                <h3 className="font-semibold">{apt.doctor_name}</h3>
                <p className="text-sm text-muted-foreground">{apt.specialty}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={STATUS_VARIANT[apt.status]} className="text-xs">
                  {t.appointments.status[apt.status]}
                </Badge>
                <Badge variant="outline" className="text-xs">
                  {t.appointments.type[apt.type]}
                </Badge>
              </div>
            </div>
            <div className="flex flex-wrap gap-3 mt-2 text-xs text-muted-foreground">
              <span className="flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" aria-hidden />
                {formatDate(apt.appointment_date)}
              </span>
              <span className="flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" aria-hidden />
                {formatTime(apt.start_time)}
              </span>
              {apt.hospital && (
                <span className="flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5" aria-hidden />
                  {apt.hospital}
                </span>
              )}
            </div>
            {apt.chief_complaint && (
              <p className="text-xs text-muted-foreground mt-1.5 italic">
                "{apt.chief_complaint}"
              </p>
            )}
            {/* M19.9 P2B — OPD token + estimated arrival window.
                M19.9 P2D — links to the live tracker for waiting/in-consult tokens. */}
            {apt.token_number != null && (
              (apt.status === "waiting" || apt.status === "in_consultation") ? (
                <Link
                  href={`/portal/appointments/${apt.id}`}
                  className="mt-2 flex items-center gap-2 rounded-lg bg-blue-50 border border-blue-200/70 px-3 py-1.5 w-fit hover:bg-blue-100 hover:border-blue-300 transition-colors group/track"
                >
                  <span className="text-[10px] uppercase tracking-wider text-blue-600 font-semibold">
                    {t.appointments.opd.yourToken}
                  </span>
                  <span className="text-lg font-bold tabular-nums text-blue-700 leading-none">
                    #{apt.token_number}
                  </span>
                  {apt.estimated_visit_time && (
                    <span className="text-[11px] text-blue-700 flex items-center gap-1 border-l border-blue-300 pl-2">
                      <Clock className="h-3 w-3" aria-hidden />
                      {t.appointments.opd.estimatedTime}: {formatOpdEta(apt.estimated_visit_time)}
                    </span>
                  )}
                  <span className="text-[11px] font-semibold text-blue-700 border-l border-blue-300 pl-2 group-hover/track:underline">
                    {t.appointments.tracker.trackLive} →
                  </span>
                </Link>
              ) : (
                <div className="mt-2 flex items-center gap-2 rounded-lg bg-blue-50 border border-blue-200/70 px-3 py-1.5 w-fit">
                  <span className="text-[10px] uppercase tracking-wider text-blue-600 font-semibold">
                    {t.appointments.opd.yourToken}
                  </span>
                  <span className="text-lg font-bold tabular-nums text-blue-700 leading-none">
                    #{apt.token_number}
                  </span>
                  {apt.estimated_visit_time && (
                    <span className="text-[11px] text-blue-700 flex items-center gap-1 border-l border-blue-300 pl-2">
                      <Clock className="h-3 w-3" aria-hidden />
                      {t.appointments.opd.estimatedTime}: {formatOpdEta(apt.estimated_visit_time)}
                    </span>
                  )}
                </div>
              )
            )}
          </div>
          {(apt.status === "confirmed" || apt.status === "waiting") && onCancel && (
            <Button
              variant="ghost"
              size="sm"
              className="shrink-0 text-destructive hover:text-destructive hover:bg-destructive/10"
              onClick={onCancel}
              disabled={cancelling}
              aria-label={`Cancel appointment with ${apt.doctor_name}`}
            >
              {cancelling ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              ) : (
                <X className="h-4 w-4" aria-hidden />
              )}
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export default function PortalAppointmentsPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const [tab, setTab] = useState<Tab>("upcoming");
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const qc = useQueryClient();
  const { toast } = useToast();
  // Cache slot per caregiver context — switching to a fresh dependent
  // must not replay the caregiver's appointments while the new fetch
  // is in flight.
  const acting = useAppStore((s) => s.activeDependentId);

  const { data = [], isLoading } = useQuery({
    queryKey: ["portal", "appointments", acting ?? "self"],
    queryFn: appointmentsApi.list,
    enabled: isAuthenticated,
    // Poll for doctor-side status changes (confirmed → completed / no_show)
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });

  const cancelMutation = useMutation({
    mutationFn: (id: string) => appointmentsApi.cancel(id),
    onMutate: (id) => setCancellingId(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["portal", "appointments"] });
      qc.invalidateQueries({ queryKey: ["portal", "dashboard"] });
      toast({ title: t.appointments.cancelAppointment, description: "Appointment cancelled successfully." });
    },
    onError: () => toast({ title: t.errors.generic, variant: "destructive" }),
    onSettled: () => setCancellingId(null),
  });

  if (!isAuthenticated) return null;

  const now = new Date();
  const filtered = data.filter((a) => {
    const d = new Date(a.appointment_date);
    // M19.9 P2B — OPD tokens (waiting / in_consultation) count as upcoming
    // alongside Teleconsult "confirmed".
    if (tab === "upcoming") return d >= now && UPCOMING_STATUSES.has(a.status);
    if (tab === "past") return d < now || a.status === "completed";
    if (tab === "cancelled") return a.status === "cancelled" || a.status === "no_show";
    return false;
  });

  const TABS: { key: Tab; label: string }[] = [
    { key: "upcoming", label: t.appointments.upcoming },
    { key: "past", label: t.appointments.past },
    { key: "cancelled", label: t.appointments.cancelled },
  ];

  return (
    <div className="space-y-6">
      <PortalPageHero
        title={t.appointments.title}
        subtitle={t.portal.appointmentsSubtitle}
        live
        actions={
          <Link
            href="/portal/appointments/new"
            className="group inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-lg shadow-blue-500/30 hover:shadow-blue-500/40 hover:bg-blue-700 transition-all"
          >
            <Calendar className="h-4 w-4" aria-hidden />
            {t.portal.bookAppointment}
          </Link>
        }
      />

      {/* Tabs */}
      <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit">
        {TABS.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cn(
              "px-4 py-1.5 rounded-md text-sm font-medium transition-colors",
              tab === key
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground"
            )}
            aria-pressed={tab === key}
          >
            {label}
            {!isLoading && (
              <span className="ml-1.5 text-xs text-muted-foreground">
                ({data.filter((a) => {
                  const d = new Date(a.appointment_date);
                  if (key === "upcoming") return d >= now && UPCOMING_STATUSES.has(a.status);
                  if (key === "past") return d < now || a.status === "completed";
                  return a.status === "cancelled" || a.status === "no_show";
                }).length})
              </span>
            )}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-xl" />)}
        </div>
      ) : filtered.length === 0 ? (
        <PortalEmptyState
          icon={Calendar}
          title={t.appointments.noAppointments}
          description={tab === "upcoming" ? t.portal.empty.apptsDesc : undefined}
          action={tab === "upcoming"
            ? { label: t.portal.bookAppointment, href: "/portal/appointments/new", icon: Calendar }
            : undefined}
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((apt, idx) => (
            <div
              key={apt.id}
              className="animate-in fade-in slide-in-from-bottom-3 duration-500"
              style={{ animationDelay: `${50 * idx}ms` }}
            >
              <AppointmentCard
                apt={apt}
                onCancel={tab === "upcoming" ? () => cancelMutation.mutate(apt.id) : undefined}
                cancelling={cancellingId === apt.id}
              />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
