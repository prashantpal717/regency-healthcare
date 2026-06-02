"use client";

/**
 * Front Desk — Availability enquiry (M19.10) — /frontdesk/enquiry
 *
 * Read-only lookup of a doctor's OPD sessions + Teleconsult availability
 * over the next 14 days. Pure reuse of the public scheduling APIs
 * (doctorsApi + sessionsApi) — no front-desk-specific backend. Lets
 * reception answer "when is Dr X next available?" at the counter.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Search, Stethoscope, CalendarDays, Video, X, IndianRupee,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  doctorsApi, sessionsApi,
  type DoctorCard, type OpdSessionOption, type TeleconsultDay,
} from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { FrontDeskPageHeader } from "@/components/frontdesk/PageHeader";

function tmpl(s: string, vars: Record<string, string | number>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

export default function FrontDeskEnquiryPage() {
  const { t } = useI18n();
  const e = t.frontDesk.enquiry;

  const [doctor, setDoctor] = useState<DoctorCard | null>(null);
  const [dq, setDq] = useState("");

  const { data: doctorResults = [], isFetching: searching } = useQuery({
    queryKey: ["frontdesk", "enquiry", "doctor-search", dq.trim()],
    queryFn: () => doctorsApi.list({ search: dq.trim() }),
    enabled: !doctor && dq.trim().length >= 2,
    staleTime: 30_000,
  });

  const { data: sessions, isLoading: loadingSessions } = useQuery({
    queryKey: ["frontdesk", "enquiry", "sessions", doctor?.id],
    queryFn: () => sessionsApi.forDoctor(doctor!.id),
    enabled: !!doctor,
  });

  return (
    <div className="space-y-6 max-w-3xl">
      <FrontDeskPageHeader title={e.title} subtitle={e.subtitle} />

      {/* Doctor picker */}
      {doctor ? (
        <Card>
          <CardContent className="p-3 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <span className="h-10 w-10 rounded-full bg-blue-500/10 flex items-center justify-center shrink-0">
                <Stethoscope className="h-5 w-5 text-blue-600" aria-hidden />
              </span>
              <div className="min-w-0">
                <p className="font-semibold truncate">{doctor.name}</p>
                <p className="text-xs text-muted-foreground truncate">{doctor.specialty} · {doctor.hospital}</p>
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              {doctor.consultation_fee > 0 && (
                <span className="hidden sm:flex items-center text-sm font-medium text-muted-foreground">
                  <IndianRupee className="h-3.5 w-3.5" aria-hidden />{doctor.consultation_fee.toLocaleString("en-IN")}
                </span>
              )}
              <Button variant="ghost" size="sm" onClick={() => { setDoctor(null); setDq(""); }}>
                <X className="h-4 w-4 mr-1" aria-hidden />{e.changeDoctor}
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          <div className="relative">
            <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
            <Input className="pl-9" placeholder={e.searchPlaceholder} value={dq} onChange={(ev) => setDq(ev.target.value)} />
          </div>
          {dq.trim().length < 2 ? (
            <p className="text-xs text-muted-foreground">{e.searchHint}</p>
          ) : searching ? (
            <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
          ) : doctorResults.length === 0 ? (
            <p className="text-sm text-muted-foreground py-3">{e.noDoctors}</p>
          ) : (
            <div className="space-y-2">
              {doctorResults.slice(0, 10).map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => setDoctor(d)}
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
          )}
        </div>
      )}

      {/* Availability */}
      {doctor && (
        <>
          {/* OPD sessions */}
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">
              <CalendarDays className="h-4 w-4" aria-hidden /> {e.opdSessions}
            </h2>
            {loadingSessions ? (
              <div className="grid sm:grid-cols-2 gap-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-14 rounded-lg" />)}</div>
            ) : (sessions?.opd_sessions.length ?? 0) === 0 ? (
              <Card><CardContent className="p-5 text-center text-sm text-muted-foreground">{e.noSessions}</CardContent></Card>
            ) : (
              <div className="grid sm:grid-cols-2 gap-2">
                {sessions!.opd_sessions.map((s: OpdSessionOption) => (
                  <Card key={s.id}>
                    <CardContent className="p-3 flex items-center justify-between">
                      <div>
                        <p className="font-medium text-sm">{s.weekday} {s.session_date.slice(5)}</p>
                        <p className="text-xs text-muted-foreground">{s.start_time}–{s.end_time}</p>
                      </div>
                      {s.is_full
                        ? <Badge variant="destructive">{e.full}</Badge>
                        : <Badge variant="secondary" className="tabular-nums">{tmpl(e.tokensLeft, { n: s.tokens_remaining, cap: s.max_capacity })}</Badge>}
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}
          </div>

          {/* Teleconsult availability */}
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">
              <Video className="h-4 w-4" aria-hidden /> {e.teleconsult}
            </h2>
            {loadingSessions ? (
              <div className="flex flex-wrap gap-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-12 w-24 rounded-lg" />)}</div>
            ) : (sessions?.teleconsult_days.length ?? 0) === 0 ? (
              <Card><CardContent className="p-5 text-center text-sm text-muted-foreground">{e.noTele}</CardContent></Card>
            ) : (
              <div className="flex flex-wrap gap-2">
                {sessions!.teleconsult_days.map((d: TeleconsultDay) => (
                  <div key={d.date} className="rounded-lg border px-3 py-2 text-center">
                    <p className="text-sm font-medium">{d.weekday} {d.date.slice(5)}</p>
                    <p className="text-[11px] text-emerald-600 font-medium">{tmpl(e.slotsFree, { n: d.free_slots })}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
