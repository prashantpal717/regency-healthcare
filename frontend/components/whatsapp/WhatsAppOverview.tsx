"use client";

/**
 * Overview tab — KPI row plus volume / peak-hour / mix charts.
 *
 * KPI ordering is deliberate: containment rate leads because it is the number
 * hospital leadership acts on (every non-contained conversation is a call the
 * front desk had to take). Volume metrics follow, cost and latency last —
 * they matter to engineering, not to the person deciding whether the bot is
 * worth expanding.
 */

import {
  Ban, Coins, Gauge, MessageCircle, MessagesSquare, ShieldCheck, Timer, Users,
} from "lucide-react";

import { StatCard } from "@/components/analytics/StatCard";
import { AreaChart, BarChart, DonutChart, PALETTE } from "@/components/analytics/charts";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppOverview } from "@/lib/hooks/useWhatsAppAnalytics";

import { Panel, PanelEmpty, PanelError, PanelLoading, formatDuration } from "./shared";

export function WhatsAppOverview({ windowDays }: { windowDays: number }) {
  const { t } = useI18n();
  const c = t.whatsappCentre;
  const { data, isLoading, isError } = useWhatsAppOverview(windowDays);

  if (isLoading) return <PanelLoading label={c.common.loading} />;
  if (isError || !data) return <PanelError label={c.common.error} />;

  const k = data.kpis;
  const hasVolume = data.volume_by_day.some((d) => d.count > 0);

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label={c.kpi.containment}
          value={`${k.containment_rate}%`}
          hint={c.kpi.containmentHint}
          icon={ShieldCheck}
          accent={PALETTE[7]}
        />
        <StatCard
          label={c.kpi.conversations}
          value={k.conversations}
          hint={`${data.today.conversations} ${c.kpi.todayVs}`}
          icon={MessagesSquare}
          accent={PALETTE[0]}
          spark={data.volume_by_day.map((d) => d.count)}
        />
        <StatCard
          label={c.kpi.messages}
          value={k.messages}
          hint={`${k.avg_turns_per_conversation} ${c.kpi.avgTurns}`}
          icon={MessageCircle}
          accent={PALETTE[1]}
        />
        <StatCard
          label={c.kpi.dau}
          value={k.daily_active_users}
          hint={`${k.active_contacts} ${c.kpi.window}`}
          icon={Users}
          accent={PALETTE[3]}
        />
        <StatCard
          label={c.kpi.escalation}
          value={`${k.escalation_rate}%`}
          icon={Users}
          accent={PALETTE[2]}
        />
        <StatCard
          label={c.kpi.fallback}
          value={`${k.fallback_rate}%`}
          icon={Ban}
          accent={PALETTE[4]}
        />
        <StatCard
          label={c.kpi.avgSession}
          value={formatDuration(Math.round(k.avg_session_seconds))}
          icon={Timer}
          accent={PALETTE[5]}
        />
        <StatCard
          label={c.kpi.cost}
          value={`₹${k.est_cost_inr.toFixed(2)}`}
          hint={`${c.kpi.latency} ${k.p95_latency_ms}ms`}
          icon={Coins}
          accent={PALETTE[9]}
        />
      </div>

      <Panel title={c.overview.volume} subtitle={c.overview.volumeSub}>
        {hasVolume ? (
          <AreaChart
            data={data.volume_by_day.map((d) => ({ label: d.label, value: d.count }))}
          />
        ) : (
          <PanelEmpty label={c.overview.noData} />
        )}
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={c.overview.peak} subtitle={c.overview.peakSub}>
          <BarChart
            data={data.peak_hours.map((d) => ({ label: d.label, value: d.count }))}
          />
        </Panel>

        <Panel title={c.overview.language} subtitle={c.overview.languageSub}>
          {data.language_distribution.length ? (
            <DonutChart
              data={data.language_distribution.map((d) => ({
                label: d.label,
                value: d.count,
              }))}
            />
          ) : (
            <PanelEmpty label={c.overview.noData} />
          )}
        </Panel>

        <Panel title={c.overview.sentiment} subtitle={c.overview.sentimentSub}>
          {data.sentiment_distribution.length ? (
            <DonutChart
              data={data.sentiment_distribution.map((d) => ({
                label: d.label,
                value: d.count,
              }))}
            />
          ) : (
            <PanelEmpty label={c.overview.noData} />
          )}
        </Panel>

        <Panel title={c.overview.resolution} subtitle={c.overview.resolutionSub}>
          {data.resolution_distribution.length ? (
            <DonutChart
              data={data.resolution_distribution.map((d) => ({
                label: d.label,
                value: d.count,
              }))}
            />
          ) : (
            <PanelEmpty label={c.overview.noData} />
          )}
        </Panel>
      </div>

      <Panel title={c.overview.intents} subtitle={c.overview.intentsSub}>
        {data.top_intents.length ? (
          <BarChart
            data={data.top_intents.map((d) => ({ label: d.label, value: d.count }))}
          />
        ) : (
          <PanelEmpty label={c.overview.noIntents} />
        )}
      </Panel>

      <p className="text-center text-[11px] text-muted-foreground">
        <Gauge className="mr-1 inline h-3 w-3" aria-hidden />
        P50 {k.p50_latency_ms}ms · P95 {k.p95_latency_ms}ms · {k.prompt_tokens.toLocaleString()} +{" "}
        {k.completion_tokens.toLocaleString()} tokens
      </p>
    </div>
  );
}
