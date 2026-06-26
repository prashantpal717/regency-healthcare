"use client";

/**
 * Command Centre → Overview tab.
 *
 * Real KPIs + chart series from `/api/voice/analytics/overview` (no mocked
 * data). Intent/sentiment panels stay empty until the Phase-3 post-call
 * pipeline fills the analytics rows, and degrade to a hint rather than a blank.
 *
 * @remarks Rendered only within the `(command-centre)` group (command_centre / admin).
 */

import { PhoneCall, CheckCircle2, Timer, Radio, ArrowUpRight, Languages, Sparkles, HeartPulse, Activity } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { StatCard } from "@/components/analytics/StatCard";
import { AreaChart, BarChart, DonutChart, PALETTE } from "@/components/analytics/charts";
import { useVoiceOverview } from "@/lib/hooks/useVoice";
import { fmtDuration, fmtPct } from "./format";

function Section({
  title, subtitle, icon: Icon, children, className,
}: {
  title: string;
  subtitle?: string;
  icon?: React.ElementType;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Card className={className}>
      <CardContent className="p-5">
        <div className="mb-4 flex items-center gap-2.5">
          {Icon && (
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Icon className="h-4 w-4" aria-hidden />
            </span>
          )}
          <div>
            <h3 className="text-sm font-semibold leading-tight">{title}</h3>
            {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
          </div>
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

/** Compact 24-column vertical bar strip for the peak-hours histogram. */
function HourBars({ data }: { data: { label: string; value: number }[] }) {
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <div className="flex h-32 items-end gap-[3px]">
      {data.map((d) => (
        <div key={d.label} className="group flex flex-1 flex-col items-center justify-end" title={`${d.label} · ${d.value}`}>
          <div
            className="w-full rounded-t bg-primary/70 transition-all group-hover:bg-primary"
            style={{ height: `${Math.max(2, (d.value / max) * 100)}%` }}
          />
          {Number(d.label.slice(0, 2)) % 6 === 0 && (
            <span className="mt-1 text-[9px] text-muted-foreground">{d.label.slice(0, 2)}</span>
          )}
        </div>
      ))}
    </div>
  );
}

export function AnalyticsOverview({ windowDays }: { windowDays: number }) {
  const { t } = useI18n();
  const c = t.commandCentre;
  const { data, isLoading, isError } = useVoiceOverview(windowDays);

  if (isLoading && !data) {
    return <p className="py-16 text-center text-sm text-muted-foreground">{c.common.loading}</p>;
  }
  if (isError || !data) {
    return <p className="py-16 text-center text-sm text-destructive">{c.common.error}</p>;
  }

  const { kpis, today } = data;
  const volume = data.volume_by_day.map((d) => ({ label: d.label.slice(5), value: d.value }));
  const hasIntents = data.top_intents.length > 0;
  const hasSentiment = data.sentiment_distribution.length > 0;
  const hasLang = data.language_distribution.length > 0;

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label={c.kpi.totalCalls} value={kpis.total_calls} icon={PhoneCall} accent={PALETTE[0]}
          hint={`${today.total_calls} ${c.kpi.todayVs}`} spark={volume.map((v) => v.value)}
        />
        <StatCard
          label={c.kpi.resolutionRate} value={fmtPct(kpis.resolution_rate)} icon={CheckCircle2} accent={PALETTE[7]}
          hint={`${kpis.resolved} ${c.kpi.resolved.toLowerCase()}`}
        />
        <StatCard
          label={c.kpi.aht} value={fmtDuration(kpis.avg_handle_time_seconds)} icon={Timer} accent={PALETTE[2]}
        />
        <StatCard
          label={c.kpi.activeCalls} value={kpis.active_calls} icon={Radio} accent={PALETTE[4]}
          hint={`${fmtPct(kpis.escalation_rate)} ${c.kpi.escalationRate.toLowerCase()}`}
        />
      </div>

      <Section title={c.overview.volume} subtitle={c.overview.volumeSub} icon={Activity}>
        {volume.length > 0 ? (
          <AreaChart data={volume} color={PALETTE[0]} />
        ) : (
          <p className="py-10 text-center text-sm text-muted-foreground">{c.overview.noData}</p>
        )}
      </Section>

      <div className="grid gap-5 lg:grid-cols-2">
        <Section title={c.overview.language} subtitle={c.overview.languageSub} icon={Languages}>
          {hasLang ? (
            <DonutChart data={data.language_distribution} centerValue={kpis.total_calls} centerLabel={c.kpi.totalCalls} />
          ) : (
            <p className="py-10 text-center text-sm text-muted-foreground">{c.overview.noData}</p>
          )}
        </Section>
        <Section title={c.overview.peak} subtitle={c.overview.peakSub} icon={ArrowUpRight}>
          <HourBars data={data.peak_hours} />
        </Section>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Section title={c.overview.intents} subtitle={c.overview.intentsSub} icon={Sparkles}>
          {hasIntents ? (
            <BarChart data={data.top_intents} multicolor />
          ) : (
            <p className="py-10 text-center text-sm text-muted-foreground">{c.overview.noIntents}</p>
          )}
        </Section>
        <Section title={c.overview.sentiment} subtitle={c.overview.sentimentSub} icon={HeartPulse}>
          {hasSentiment ? (
            <DonutChart data={data.sentiment_distribution} />
          ) : (
            <p className="py-10 text-center text-sm text-muted-foreground">{c.overview.noIntents}</p>
          )}
        </Section>
      </div>
    </div>
  );
}
