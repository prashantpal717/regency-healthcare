"use client";

/**
 * Locum & Contract — /hr/locum (HR programme P3.S4).
 *
 * Gated to hr_manager / admin. Lists temporary-clinician engagements with
 * their lifecycle actions (activate / complete / cancel) and, when expanded,
 * the worked sessions + per-session pay. Activation is credential-gated by the
 * backend (a 400 is surfaced inline) — a locum can't go active without a
 * verified credentialing record.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, ShieldCheck, ShieldAlert, Loader2, ChevronDown, ChevronRight, UserCog, Plus,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { locumApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function statusVariant(s: string): "default" | "secondary" | "destructive" {
  if (s === "active") return "default";
  if (s === "cancelled") return "destructive";
  return "secondary";
}

function LocumInner() {
  const { t, isHindi } = useI18n();
  const l = t.locum;
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState<string | null>(null);
  const [actingId, setActingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const engagements = useQuery({
    queryKey: ["hr", "locum", "engagements"],
    queryFn: () => locumApi.listEngagements(),
  });

  const decide = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "activate" | "complete" | "cancel" }) =>
      locumApi.decide(id, action),
    onMutate: ({ id }) => { setActingId(id); setError(null); },
    onError: (e: unknown) => setError(e instanceof Error ? e.message : String(e)),
    onSettled: () => {
      setActingId(null);
      qc.invalidateQueries({ queryKey: ["hr", "locum"] });
    },
  });

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {l.back}
      </Link>

      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{l.eyebrow}</p>
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{l.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{l.subtitle}</p>
      </div>

      <div className="flex items-start gap-2 rounded-lg border border-primary/20 bg-primary/5 p-3 text-xs text-muted-foreground mb-5">
        <ShieldCheck className="h-4 w-4 text-primary shrink-0 mt-0.5" aria-hidden />
        <span>{l.gateNote}</span>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">
          {error}
        </div>
      )}

      {engagements.isLoading ? (
        <Skeleton className="h-48 w-full rounded-xl" />
      ) : !engagements.data || engagements.data.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <UserCog className="h-8 w-8" aria-hidden />
            <p className="text-sm">{l.noEngagements}</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {engagements.data.map((e) => {
            const busy = actingId === e.id && decide.isPending;
            const isOpen = expanded === e.id;
            return (
              <Card key={e.id}>
                <CardContent className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="font-medium">{e.employee_name ?? e.employee_id}</p>
                        <Badge variant={statusVariant(e.status)}>
                          {l.statusLabel[e.status as keyof typeof l.statusLabel] ?? e.status}
                        </Badge>
                        {e.credentialed ? (
                          <span className="inline-flex items-center gap-1 text-[11px] text-emerald-600">
                            <ShieldCheck className="h-3 w-3" aria-hidden />{l.credentialed}
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-[11px] text-amber-600">
                            <ShieldAlert className="h-3 w-3" aria-hidden />{l.notCredentialed}
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-muted-foreground mt-1">
                        {e.agency && `${e.agency} · `}
                        {e.start_date}{e.end_date ? ` → ${e.end_date}` : ""}
                        {" · "}{formatINR(e.rate_paise)} {l.rateBasis[e.rate_basis as keyof typeof l.rateBasis] ?? e.rate_basis}
                      </p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {l.payable}: <b>{formatINR(e.total_payable_paise)}</b>
                        {e.unpaid_paise > 0 && ` · ${l.unpaid}: ${formatINR(e.unpaid_paise)}`}
                        {" · "}{e.sessions_count} {l.sessions.toLowerCase()}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2 shrink-0">
                      {(e.status === "proposed" || e.status === "credentialing") && (
                        <Button size="sm" disabled={busy} onClick={() => decide.mutate({ id: e.id, action: "activate" })}>
                          {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : null}
                          {l.activate}
                        </Button>
                      )}
                      {e.status === "active" && (
                        <Button size="sm" variant="outline" disabled={busy} onClick={() => decide.mutate({ id: e.id, action: "complete" })}>
                          {l.complete}
                        </Button>
                      )}
                      {e.status !== "completed" && e.status !== "cancelled" && (
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => decide.mutate({ id: e.id, action: "cancel" })}>
                          {l.cancel}
                        </Button>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => setExpanded(isOpen ? null : e.id)}>
                        {isOpen ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}
                        {l.view}
                      </Button>
                    </div>
                  </div>

                  {isOpen && <SessionsPanel engagementId={e.id} canLog={e.status === "active"} />}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

function SessionsPanel({ engagementId, canLog }: { engagementId: string; canLog: boolean }) {
  const { t } = useI18n();
  const l = t.locum;
  const qc = useQueryClient();
  const [day, setDay] = useState(() => new Date().toISOString().slice(0, 10));
  const [units, setUnits] = useState("1");

  const detail = useQuery({
    queryKey: ["hr", "locum", "engagement", engagementId],
    queryFn: () => locumApi.getEngagement(engagementId),
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["hr", "locum", "engagement", engagementId] });
    qc.invalidateQueries({ queryKey: ["hr", "locum", "engagements"] });
  };
  const logSession = useMutation({
    mutationFn: () => locumApi.logSession(engagementId, { date: day, units: Number(units) || 1 }),
    onSuccess: invalidate,
  });
  const pay = useMutation({
    mutationFn: (sessionId: string) => locumApi.paySession(sessionId),
    onSuccess: invalidate,
  });

  if (detail.isLoading) return <Skeleton className="h-20 w-full rounded-md mt-3" />;
  const sessions = detail.data?.sessions ?? [];

  return (
    <div className="mt-3 border-t pt-3">
      {canLog && (
        <div className="flex flex-wrap items-end gap-2 mb-3">
          <Input type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label={l.date} className="w-auto" />
          <Input
            type="number" min="0.5" step="0.5" value={units}
            onChange={(e) => setUnits(e.target.value)} aria-label={l.units} className="w-24"
          />
          <Button size="sm" disabled={logSession.isPending} onClick={() => logSession.mutate()}>
            {logSession.isPending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Plus className="h-4 w-4 mr-1" aria-hidden />}
            {l.logSession}
          </Button>
        </div>
      )}
      {sessions.length === 0 ? (
        <p className="text-xs text-muted-foreground">{l.noSessions}</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <th className="py-1.5 font-medium">{l.date}</th>
              <th className="py-1.5 font-medium">{l.units}</th>
              <th className="py-1.5 font-medium text-right">{l.amount}</th>
              <th className="py-1.5" />
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => (
              <tr key={s.id} className="border-t">
                <td className="py-2">{s.date}</td>
                <td className="py-2">{s.units}</td>
                <td className="py-2 text-right font-mono">{formatINR(s.amount_paise)}</td>
                <td className="py-2 text-right">
                  {s.is_paid ? (
                    <Badge variant="secondary">{l.paid}</Badge>
                  ) : (
                    <Button size="sm" variant="outline" disabled={pay.isPending} onClick={() => pay.mutate(s.id)}>
                      {l.markPaid}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function HRLocumPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <LocumInner />
    </AdminGuard>
  );
}
