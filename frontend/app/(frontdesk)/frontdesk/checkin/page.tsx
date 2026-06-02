"use client";

/**
 * Front Desk — Check-in board (M19.10) — /frontdesk/checkin
 *
 * Today's appointments for the selected hospital, split into "awaiting
 * arrival" and "arrived". Reception marks a patient arrived (idempotent
 * POST) which stamps checked_in_at; the row moves to the arrived list.
 * Polls every 30s and re-reads after each check-in.
 */

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Search, UserCheck, Clock, CheckCircle2, Loader2, Stethoscope, Video,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { frontDeskApi, type CheckinRow, ApiError } from "@/lib/api";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { FrontDeskPageHeader } from "@/components/frontdesk/PageHeader";

function tmpl(s: string, vars: Record<string, string>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
}

function fmtTime(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function FrontDeskCheckinPage() {
  const { t } = useI18n();
  const c = t.frontDesk.checkin;
  const { toast } = useToast();
  const { hospitalId } = useFrontDeskHospital();
  const qc = useQueryClient();
  const [filter, setFilter] = useState("");

  const boardKey = ["frontdesk", "checkin", hospitalId] as const;
  const { data, isLoading } = useQuery({
    queryKey: boardKey,
    queryFn: () => frontDeskApi.checkinBoard(hospitalId ?? undefined),
    enabled: !!hospitalId,
    refetchInterval: 30_000,
  });

  const checkIn = useMutation({
    mutationFn: (id: string) => frontDeskApi.checkIn(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: boardKey }),
    onError: (err) => {
      const e = err as ApiError;
      let msg = c.checkinFailed;
      try { const b = JSON.parse(e.message ?? ""); if (b?.detail) msg = b.detail; } catch { /* */ }
      toast({ title: msg, variant: "destructive" });
    },
  });

  const { pending, arrived } = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const rows = (data?.rows ?? []).filter(
      (r) => !f || r.patient_name.toLowerCase().includes(f) || r.doctor_name.toLowerCase().includes(f),
    );
    return {
      pending: rows.filter((r) => !r.checked_in_at),
      arrived: rows.filter((r) => r.checked_in_at),
    };
  }, [data, filter]);

  function Row({ r }: { r: CheckinRow }) {
    const isOpd = r.type === "opd";
    const busy = checkIn.isPending && checkIn.variables === r.appointment_id;
    return (
      <Card>
        <CardContent className="p-3 flex items-center gap-3">
          <span className="h-9 w-9 rounded-full bg-muted flex items-center justify-center shrink-0">
            {isOpd ? <Stethoscope className="h-4 w-4 text-blue-600" aria-hidden />
                   : <Video className="h-4 w-4 text-violet-600" aria-hidden />}
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold truncate">{r.patient_name}</p>
            <p className="text-xs text-muted-foreground truncate">
              {r.doctor_name} · {isOpd ? c.typeOpd : c.typeTele} · {r.appointment_time}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {r.is_walk_in && <Badge variant="outline" className="text-cyan-600 border-cyan-300">{c.walkIn}</Badge>}
            {isOpd && r.token_number != null && (
              <Badge variant="secondary" className="tabular-nums">{c.tokenAbbr} #{r.token_number}</Badge>
            )}
            {r.checked_in_at ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                <CheckCircle2 className="h-4 w-4" aria-hidden />
                {tmpl(c.arrivedAt, { time: fmtTime(r.checked_in_at) })}
              </span>
            ) : (
              <Button size="sm" disabled={busy} onClick={() => checkIn.mutate(r.appointment_id)}>
                {busy
                  ? <><Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />{c.marking}</>
                  : <><UserCheck className="h-4 w-4 mr-1.5" aria-hidden />{c.markArrived}</>}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <FrontDeskPageHeader title={c.title} subtitle={c.subtitle} />

      <div className="relative">
        <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
        <Input className="pl-9" placeholder={c.searchPlaceholder} value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>

      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}</div>
      ) : (data?.rows.length ?? 0) === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{c.empty}</CardContent></Card>
      ) : (
        <div className="space-y-6">
          {/* Awaiting arrival */}
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">
              <Clock className="h-4 w-4" aria-hidden /> {c.pending}
              <Badge variant="secondary" className="tabular-nums">{pending.length}</Badge>
            </h2>
            {pending.length === 0 ? (
              <p className="text-sm text-muted-foreground flex items-center gap-1.5 py-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden /> {c.allArrived}
              </p>
            ) : (
              <div className="space-y-2">{pending.map((r) => <Row key={r.appointment_id} r={r} />)}</div>
            )}
          </div>

          {/* Arrived */}
          {arrived.length > 0 && (
            <div>
              <h2 className="flex items-center gap-2 text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">
                <UserCheck className="h-4 w-4" aria-hidden /> {c.arrived}
                <Badge variant="secondary" className="tabular-nums">{arrived.length}</Badge>
              </h2>
              <div className="space-y-2 opacity-80">{arrived.map((r) => <Row key={r.appointment_id} r={r} />)}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
