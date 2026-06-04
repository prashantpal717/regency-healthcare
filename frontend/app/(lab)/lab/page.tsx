"use client";

/**
 * Lab worklist — the portal landing page (L1-D).
 *
 * Polls the order list every 5 s (admin-portal live-queue convention) and
 * renders each order with priority + status badges and an "Open" action
 * into the order workspace (collection / result entry). A header card
 * surfaces the pathologist sign-out backlog and a quick link to
 * accessioning.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ClipboardCheck, ScanLine, FlaskConical, ArrowRight } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { labApi } from "@/lib/api";
import { formatDateTime } from "@/lib/utils/format";
import { orderStatusVariant, priorityVariant } from "@/lib/lab/labStatus";

export default function LabWorklistPage() {
  const { t } = useI18n();
  const m = t.lab.dashboard;

  const orders = useQuery({
    queryKey: ["lab", "orders"],
    queryFn: () => labApi.listOrders({ size: 50 }),
    refetchInterval: 5000,
  });
  const pending = useQuery({
    queryKey: ["lab", "validations"],
    queryFn: () => labApi.validations(),
    refetchInterval: 5000,
  });
  const metrics = useQuery({
    queryKey: ["lab", "metrics"],
    queryFn: () => labApi.metrics(),
    refetchInterval: 5000,
  });

  const statusLabel = (s: string) => (t.lab.status as Record<string, string>)[s] ?? s;
  const priorityLabel = (p: string) => (t.lab.priority as Record<string, string>)[p] ?? p;

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
      </div>

      {/* KPI strip (L2-D) */}
      {metrics.data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {([
            ["pendingCollection", metrics.data.pending_collection, "text-foreground"],
            ["inLab", metrics.data.in_lab, "text-foreground"],
            ["awaitingSignout", metrics.data.awaiting_signout, "text-amber-600"],
            ["releasedToday", metrics.data.released_today, "text-teal-600"],
            ["avgTat", metrics.data.avg_tat_minutes, "text-foreground"],
            ["breaches", metrics.data.sla_breaches, metrics.data.sla_breaches > 0 ? "text-rose-600" : "text-foreground"],
          ] as const).map(([key, value, color]) => (
            <Card key={key}>
              <CardContent className="py-3">
                <p className={`text-2xl font-bold tabular-nums ${color}`}>{value}</p>
                <p className="text-[11px] text-muted-foreground mt-0.5">
                  {(t.lab.metrics as Record<string, string>)[key]}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Quick cards */}
      <div className="grid gap-3 sm:grid-cols-2">
        <Link href="/lab/validations" className="block">
          <Card className="hover:border-teal-500/40 transition-colors">
            <CardContent className="flex items-center gap-3 py-4">
              <div className="h-10 w-10 rounded-lg bg-teal-500/10 flex items-center justify-center">
                <ClipboardCheck className="h-5 w-5 text-teal-600" aria-hidden />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-foreground">{t.lab.validation.queue}</p>
                <p className="text-xs text-muted-foreground">{m.pending}</p>
              </div>
              <Badge variant={pending.data && pending.data.length > 0 ? "warning" : "secondary"}>
                {pending.data?.length ?? 0}
              </Badge>
            </CardContent>
          </Card>
        </Link>
        <Link href="/lab/accession" className="block">
          <Card className="hover:border-teal-500/40 transition-colors">
            <CardContent className="flex items-center gap-3 py-4">
              <div className="h-10 w-10 rounded-lg bg-teal-500/10 flex items-center justify-center">
                <ScanLine className="h-5 w-5 text-teal-600" aria-hidden />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-foreground">{t.lab.accession.title}</p>
                <p className="text-xs text-muted-foreground">{t.lab.accession.subtitle}</p>
              </div>
              <ArrowRight className="h-4 w-4 text-muted-foreground" aria-hidden />
            </CardContent>
          </Card>
        </Link>
      </div>

      {/* Worklist */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FlaskConical className="h-4 w-4 text-teal-600" aria-hidden />
            {m.orders}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {orders.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : orders.isError ? (
            <p className="text-sm text-destructive">{t.lab.common.error}</p>
          ) : !orders.data || orders.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{m.noOrders}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.patient}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="priority" />
                    <th className="py-2 pr-3 font-medium">{m.tests}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="status" />
                    <th className="py-2 pr-3 font-medium">{m.created}</th>
                    <th className="py-2 font-medium text-right">{m.actions}</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.data.map((o) => (
                    <tr key={o.id} className="border-b last:border-0 hover:bg-accent/40">
                      <td className="py-2.5 pr-3 font-medium text-foreground">
                        {o.patient_name ?? "—"}
                      </td>
                      <td className="py-2.5 pr-3">
                        <Badge variant={priorityVariant(o.priority)}>{priorityLabel(o.priority)}</Badge>
                      </td>
                      <td className="py-2.5 pr-3 tabular-nums">{o.test_count}</td>
                      <td className="py-2.5 pr-3">
                        <Badge variant={orderStatusVariant(o.status)}>{statusLabel(o.status)}</Badge>
                      </td>
                      <td className="py-2.5 pr-3 text-xs text-muted-foreground">
                        {o.created_at ? formatDateTime(o.created_at) : "—"}
                      </td>
                      <td className="py-2.5 text-right">
                        <Button asChild variant="outline" size="sm">
                          <Link href={`/lab/collection/${o.id}`}>{m.open}</Link>
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
