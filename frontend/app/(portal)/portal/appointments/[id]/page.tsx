"use client";

/**
 * Live OPD token tracker (M19.9 Phase 2D) — `/portal/appointments/[id]`.
 *
 * Shows the patient where they are in the doctor's live OPD queue:
 *   - their token number
 *   - which token is in the room now
 *   - how many patients are still ahead
 *   - estimated time + minutes remaining + a suggested arrival window
 *
 * Live updates: the page loads a one-shot REST snapshot
 * (`appointmentsApi.tracker`) then attaches to the session SSE stream
 * (`GET /api/sessions/{id}/stream`) via the browser's native EventSource.
 * Each pushed event (token_called / token_completed / eta_recomputed / …)
 * triggers a snapshot refetch — the snapshot stays the single source of
 * truth for position + ETA while SSE provides the "something changed" signal
 * (far snappier than the 30 s backstop poll). Teleconsult/legacy appointments
 * (`is_opd=false`) fall back to a link to the appointments list.
 */

import { useEffect } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Clock, Users, CheckCircle2, XCircle, Stethoscope, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { appointmentsApi, sessionsApi, type QueueStreamEvent } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { cn } from "@/lib/utils";

/** ISO datetime (UTC wall-clock) → "HH:MM", reading UTC parts directly so
 *  a 09:00-intended time doesn't shift by the viewer's locale. */
function hhmm(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

/** Suggested arrival window = ETA ± 15 min. */
function arrivalWindow(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  const lo = new Date(d.getTime() - 15 * 60_000);
  const hi = new Date(d.getTime() + 15 * 60_000);
  const fmt = (x: Date) =>
    `${String(x.getUTCHours()).padStart(2, "0")}:${String(x.getUTCMinutes()).padStart(2, "0")}`;
  return `${fmt(lo)}–${fmt(hi)}`;
}

function tmpl(s: string, vars: Record<string, string | number>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

export default function AppointmentTrackerPage({ params }: { params: { id: string } }) {
  // Next.js 14 passes dynamic-route params as a plain object (not a Promise).
  const { id } = params;
  const { t, isHindi } = useI18n();
  const tr = t.appointments.tracker;
  const { isAuthenticated } = useRequireAuth();

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["portal", "tracker", id],
    queryFn: () => appointmentsApi.tracker(id),
    enabled: isAuthenticated,
    refetchInterval: 30_000,           // backstop; SSE drives the snappy updates
    refetchOnWindowFocus: true,
  });

  // Attach to the session SSE stream once we know the session id. Each event
  // just nudges a refetch — the snapshot remains the source of truth.
  const sessionId = data?.is_opd ? data.session_id : null;
  const terminal = data?.status === "completed" || data?.status === "cancelled" || data?.status === "no_show";
  useEffect(() => {
    if (!sessionId || terminal) return;
    const es = new EventSource(sessionsApi.streamUrl(sessionId));
    es.onmessage = (e) => {
      try {
        JSON.parse(e.data) as QueueStreamEvent;  // validate framing
      } catch {
        return;
      }
      refetch();
    };
    // On a transient drop the browser's EventSource auto-reconnects on its
    // own; we don't close here (and the 30 s poll backstops either way).
    return () => es.close();
  }, [sessionId, terminal, refetch]);

  if (!isAuthenticated) return null;

  if (isLoading) {
    return (
      <div className="space-y-6 max-w-2xl">
        <Skeleton className="h-20 rounded-xl" />
        <Skeleton className="h-56 rounded-xl" />
      </div>
    );
  }

  const backLink = (
    <Link
      href="/portal/appointments"
      className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="h-4 w-4" aria-hidden />
      {tr.back}
    </Link>
  );

  // Non-OPD or missing → fall back to the appointments list.
  if (!data || !data.is_opd) {
    return (
      <div className="space-y-4 max-w-2xl">
        {backLink}
        <Card><CardContent className="p-8 text-center">
          <p className="text-sm text-muted-foreground">{tr.notOpd}</p>
        </CardContent></Card>
      </div>
    );
  }

  const serving = data.current_serving_token;
  const myToken = data.token_number ?? 0;
  const ahead = data.position_in_queue ?? 0;

  // Status banner state.
  const isMine = serving != null && serving === myToken;
  const done = data.status === "completed";
  const noShow = data.status === "no_show";
  const cancelled = data.status === "cancelled";

  return (
    <div className="space-y-6 max-w-2xl">
      {backLink}
      <PortalPageHero
        title={tr.title}
        subtitle={tmpl(tr.withDoctor, { doctor: data.doctor_name })}
        live={!terminal}
      />

      {/* Status banner */}
      {done ? (
        <Banner tone="success" icon={CheckCircle2} text={tr.statusCompleted} isHindi={isHindi} />
      ) : noShow ? (
        <Banner tone="muted" icon={XCircle} text={tr.statusNoShow} isHindi={isHindi} />
      ) : cancelled ? (
        <Banner tone="muted" icon={XCircle} text={tr.statusCancelled} isHindi={isHindi} />
      ) : isMine ? (
        <Banner tone="success" icon={Stethoscope} text={tr.statusYourTurn} isHindi={isHindi} />
      ) : (
        <Banner tone="info" icon={Loader2} spin text={tr.statusWaiting} isHindi={isHindi} />
      )}

      {/* Token cards */}
      <div className="grid grid-cols-2 gap-4">
        <Card className="border-2 border-blue-200">
          <CardContent className="p-5 text-center">
            <p className="text-[11px] uppercase tracking-wider text-blue-600 font-semibold">
              {tr.yourToken}
            </p>
            <p className="text-5xl font-bold tabular-nums text-blue-700 mt-1">#{myToken}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-5 text-center">
            <p className="text-[11px] uppercase tracking-wider text-muted-foreground font-semibold">
              {tr.nowServing}
            </p>
            <p className="text-5xl font-bold tabular-nums mt-1">
              {serving != null ? `#${serving}` : "—"}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Position + ETA (hidden once terminal) */}
      {!terminal && (
        <Card>
          <CardContent className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 text-sm text-muted-foreground">
                <Users className="h-4 w-4" aria-hidden />
                {tr.aheadOfYou}
              </span>
              <span className="text-lg font-bold tabular-nums">
                {ahead === 0 ? tr.youAreNext : ahead}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 text-sm text-muted-foreground">
                <Clock className="h-4 w-4" aria-hidden />
                {tr.estimatedTime}
              </span>
              <span className="text-lg font-bold tabular-nums">
                {hhmm(data.estimated_visit_time)}
              </span>
            </div>
            {data.eta_minutes_remaining != null && (
              <div className="flex items-center justify-between">
                <span className="text-sm text-muted-foreground">{tr.minutesRemaining}</span>
                <Badge variant="secondary" className="tabular-nums">
                  {tmpl(tr.minutesFmt, { n: data.eta_minutes_remaining })}
                </Badge>
              </div>
            )}
            {arrivalWindow(data.estimated_visit_time) && (
              <p className="text-xs text-center text-muted-foreground pt-1 border-t">
                {tmpl(tr.arrivalWindow, { window: arrivalWindow(data.estimated_visit_time)! })}
              </p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function Banner({ tone, icon: Icon, text, spin, isHindi }: {
  tone: "success" | "info" | "muted";
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  text: string;
  spin?: boolean;
  isHindi?: boolean;
}) {
  const cls = {
    success: "bg-emerald-50 border-emerald-200 text-emerald-800",
    info: "bg-blue-50 border-blue-200 text-blue-800",
    muted: "bg-muted border-border text-muted-foreground",
  }[tone];
  return (
    <div className={cn("flex items-center gap-3 rounded-lg border px-4 py-3", cls, isHindi && "font-hindi")}>
      <Icon className={cn("h-5 w-5 shrink-0", spin && "animate-spin")} aria-hidden />
      <p className="text-sm font-medium">{text}</p>
    </div>
  );
}
