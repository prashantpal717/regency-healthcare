"use client";

/**
 * Bot Health tab — latency, spend, delivery quality, and derived alerts.
 *
 * The template table exists because Meta can degrade a template's quality
 * rating and pause it outright, which is otherwise invisible from inside the
 * app: a paused template simply stops delivering, and the first symptom is
 * patients not receiving reminders. Delivery and read rates per template make
 * that failure visible before anyone complains.
 */

import { AlertTriangle, Ban, Coins, Gauge, Send, Timer } from "lucide-react";

import { StatCard } from "@/components/analytics/StatCard";
import { AreaChart, PALETTE } from "@/components/analytics/charts";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppHealth } from "@/lib/hooks/useWhatsAppAnalytics";

import { Panel, PanelEmpty, PanelError, PanelLoading } from "./shared";

export function BotHealth({ windowDays }: { windowDays: number }) {
  const { t } = useI18n();
  const c = t.whatsappCentre;
  const { data, isLoading, isError } = useWhatsAppHealth(windowDays);

  if (isLoading) return <PanelLoading label={c.common.loading} />;
  if (isError || !data) return <PanelError label={c.common.error} />;

  return (
    <div className="space-y-5">
      {/* Alerts first — if something is wrong it should be the first thing read. */}
      {data.alerts.length > 0 && (
        <div className="space-y-2">
          {data.alerts.map((a) => (
            <Card
              key={a.metric}
              className={cn(
                "flex items-start gap-3 border-l-4 p-4 text-sm",
                a.level === "critical"
                  ? "border-l-destructive bg-destructive/5"
                  : "border-l-amber-500 bg-amber-50/60 dark:bg-amber-950/20",
              )}
            >
              <AlertTriangle
                className={cn(
                  "mt-0.5 h-4 w-4 shrink-0",
                  a.level === "critical" ? "text-destructive" : "text-amber-500",
                )}
                aria-hidden
              />
              <span>{a.message}</span>
            </Card>
          ))}
        </div>
      )}
      {data.alerts.length === 0 && (
        <Card className="p-4 text-sm text-muted-foreground">{c.health.noAlerts}</Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label={`${c.health.latency} ${c.health.p50}`}
          value={`${data.p50_latency_ms}ms`}
          hint={`${c.health.p95} ${data.p95_latency_ms}ms · ${c.health.p99} ${data.p99_latency_ms}ms`}
          icon={Timer}
          accent={PALETTE[0]}
        />
        <StatCard
          label={c.health.fallbackRate}
          value={`${data.fallback_rate}%`}
          icon={Ban}
          accent={PALETTE[4]}
        />
        <StatCard
          label={c.health.failedSends}
          value={`${data.failed_send_rate}%`}
          icon={Send}
          accent={PALETTE[2]}
        />
        <StatCard
          label={c.health.cost}
          value={`₹${data.est_cost_inr.toFixed(2)}`}
          hint={`${data.prompt_tokens.toLocaleString()} + ${data.completion_tokens.toLocaleString()}`}
          icon={Coins}
          accent={PALETTE[9]}
        />
      </div>

      <Panel title={c.health.cost} subtitle={c.health.costSub}>
        {data.cost_by_day.length ? (
          <AreaChart
            data={data.cost_by_day.map((d) => ({ label: d.label, value: d.value }))}
            color="#f59e0b"
          />
        ) : (
          <PanelEmpty label={c.overview.noData} />
        )}
      </Panel>

      <Panel title={c.health.templates} subtitle={c.health.templatesSub}>
        {data.templates.length === 0 ? (
          <PanelEmpty label={c.health.noTemplates} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="py-2 text-left font-medium">{c.health.colTemplate}</th>
                  <th className="py-2 text-right font-medium">{c.health.colSent}</th>
                  <th className="py-2 text-right font-medium">{c.health.colDelivered}</th>
                  <th className="py-2 text-right font-medium">{c.health.colRead}</th>
                  <th className="py-2 text-right font-medium">{c.health.colFailed}</th>
                </tr>
              </thead>
              <tbody>
                {data.templates.map((tpl) => (
                  <tr key={tpl.template_name} className="border-b last:border-0">
                    <td className="py-2.5 font-medium">{tpl.template_name}</td>
                    <td className="py-2.5 text-right tabular-nums">{tpl.sent}</td>
                    <td className="py-2.5 text-right tabular-nums">
                      {tpl.delivered}
                      <span className="ml-1 text-xs text-muted-foreground">
                        ({tpl.delivery_rate}%)
                      </span>
                    </td>
                    <td className="py-2.5 text-right tabular-nums">
                      {tpl.read}
                      <span className="ml-1 text-xs text-muted-foreground">
                        ({tpl.read_rate}%)
                      </span>
                    </td>
                    <td
                      className={cn(
                        "py-2.5 text-right tabular-nums",
                        tpl.failed > 0 && "font-semibold text-destructive",
                      )}
                    >
                      {tpl.failed}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {data.pending_analytics > 0 && (
        <p className="text-center text-[11px] text-muted-foreground">
          <Gauge className="mr-1 inline h-3 w-3" aria-hidden />
          {c.health.backlog}: {data.pending_analytics}
        </p>
      )}
    </div>
  );
}
