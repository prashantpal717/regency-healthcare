"use client";

/**
 * Front Desk Dashboard (M19.10) — /frontdesk
 *
 * Today-at-a-glance for the selected hospital: KPI strip + expected-fee
 * highlight + quick actions + a per-doctor strip (waiting / checked-in +
 * now-serving token). Polls every 30s. Hospital comes from the shared
 * FrontDeskHospitalProvider. Visual language matches the doctor portal.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  CalendarCheck, UserCheck, Clock, CheckCircle2, UserPlus, UserX,
  IndianRupee, Stethoscope, CalendarPlus, CheckSquare, Receipt,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { frontDeskApi } from "@/lib/api";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";
import { FrontDeskPageHeader } from "@/components/frontdesk/PageHeader";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export default function FrontDeskDashboardPage() {
  const { t } = useI18n();
  const d = t.frontDesk.dashboard;
  const nav = t.frontDesk.nav;
  const { hospitalId } = useFrontDeskHospital();

  const { data, isLoading } = useQuery({
    queryKey: ["frontdesk", "today", hospitalId],
    queryFn: () => frontDeskApi.today(hospitalId ?? undefined),
    enabled: !!hospitalId,
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  });

  const c = data?.counts;
  const kpis = [
    { key: "appointments", value: c?.appointments, icon: CalendarCheck, label: d.appointments, bg: "bg-blue-500/10",    text: "text-blue-600" },
    { key: "checkedIn",    value: c?.checked_in,   icon: UserCheck,     label: d.checkedIn,    bg: "bg-emerald-500/10", text: "text-emerald-600" },
    { key: "waiting",      value: c?.waiting,      icon: Clock,         label: d.waiting,      bg: "bg-amber-500/10",   text: "text-amber-600" },
    { key: "completed",    value: c?.completed,    icon: CheckCircle2,  label: d.completed,    bg: "bg-violet-500/10",  text: "text-violet-600" },
    { key: "walkIns",      value: c?.walk_ins,     icon: UserPlus,      label: d.walkIns,      bg: "bg-cyan-500/10",    text: "text-cyan-600" },
    { key: "noShows",      value: c?.no_shows,     icon: UserX,         label: d.noShows,      bg: "bg-rose-500/10",    text: "text-rose-600" },
  ] as const;

  const actions = [
    { href: "/frontdesk/patients", icon: UserPlus,     label: nav.patients },
    { href: "/frontdesk/book",     icon: CalendarPlus, label: nav.book },
    { href: "/frontdesk/checkin",  icon: CheckSquare,  label: nav.checkin },
    { href: "/frontdesk/billing",  icon: Receipt,      label: nav.billing },
  ];

  return (
    <div className="space-y-8 max-w-6xl">
      <FrontDeskPageHeader title={d.title} subtitle={d.subtitle} />

      {/* KPI strip */}
      <div className="grid gap-3 sm:gap-4 grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
        {kpis.map(({ key, value, icon: Icon, label, bg, text }) => (
          <Card key={key} className="hover:shadow-md transition-shadow">
            <CardContent className="p-5">
              <div className="flex items-center justify-between mb-3">
                <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground truncate">
                  {label}
                </p>
                <div className={cn("h-9 w-9 rounded-lg flex items-center justify-center shrink-0", bg)}>
                  <Icon className={cn("h-4 w-4", text)} aria-hidden />
                </div>
              </div>
              {isLoading ? <Skeleton className="h-9 w-12" /> : (
                <p className="text-3xl font-bold tabular-nums">{value ?? 0}</p>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Expected fee + quick actions */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* Expected fee highlight */}
        <Card className="bg-gradient-to-br from-emerald-500/10 via-background to-background ring-1 ring-emerald-500/20">
          <CardContent className="p-6 flex flex-col justify-center h-full">
            <div className="flex items-center gap-2 mb-2">
              <span className="h-9 w-9 rounded-lg bg-emerald-500/15 flex items-center justify-center">
                <IndianRupee className="h-4 w-4 text-emerald-600" aria-hidden />
              </span>
              <p className="text-sm font-medium text-muted-foreground">{d.expectedFee}</p>
            </div>
            <p className="text-3xl font-bold tabular-nums text-emerald-700">
              {isLoading ? "—" : `₹${(c?.expected_fee ?? 0).toLocaleString("en-IN")}`}
            </p>
          </CardContent>
        </Card>

        {/* Quick actions */}
        <Card className="lg:col-span-2">
          <CardContent className="p-5">
            <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground mb-3">
              {d.quickActions}
            </p>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {actions.map(({ href, icon: Icon, label }) => (
                <Link
                  key={href}
                  href={href}
                  className="group flex flex-col items-center gap-2 rounded-xl border p-4 text-center transition-colors hover:border-violet-400 hover:bg-violet-50/40"
                >
                  <span className="h-10 w-10 rounded-full bg-violet-500/10 flex items-center justify-center group-hover:bg-violet-500/15 transition-colors">
                    <Icon className="h-5 w-5 text-violet-600" aria-hidden />
                  </span>
                  <span className="text-xs font-medium">{label}</span>
                </Link>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Per-doctor strip */}
      <div>
        <h2 className="text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">{d.byDoctor}</h2>
        {isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}
          </div>
        ) : (data?.by_doctor.length ?? 0) === 0 ? (
          <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{d.noActivity}</CardContent></Card>
        ) : (
          <div className="space-y-2">
            {data!.by_doctor.map((row) => (
              <Card key={row.doctor_id} className="hover:shadow-sm transition-shadow">
                <CardContent className="p-3 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="h-9 w-9 rounded-full bg-blue-500/10 flex items-center justify-center shrink-0">
                      <Stethoscope className="h-4 w-4 text-blue-600" aria-hidden />
                    </span>
                    <p className="font-semibold truncate">{row.doctor_name}</p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 text-xs">
                    <Badge variant="secondary" className="tabular-nums">{d.waiting}: {row.waiting}</Badge>
                    <Badge variant="outline" className="tabular-nums">{d.checkedIn}: {row.checked_in}</Badge>
                    {row.next_token != null && (
                      <Badge className="tabular-nums bg-emerald-600 hover:bg-emerald-600">{d.nextToken} #{row.next_token}</Badge>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
