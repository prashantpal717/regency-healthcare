"use client";

/**
 * Sentiment tab — daily mix, weekday×hour heatmap, and the flagged queue.
 *
 * The heatmap uses the diverging ramp rather than plain intensity: the question
 * this panel answers is "*when* do conversations go badly", which a
 * single-hue volume map cannot show — a busy hour and a bad hour would look
 * identical.
 */

import { AlertTriangle } from "lucide-react";

import { AreaChart, Heatmap } from "@/components/analytics/charts";
import { Badge } from "@/components/ui/badge";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppSentimentTrends } from "@/lib/hooks/useWhatsAppAnalytics";

import {
  Panel, PanelEmpty, PanelError, PanelLoading, SentimentBadge, formatDateTime,
} from "./shared";

export function SentimentPanel({ windowDays }: { windowDays: number }) {
  const { t, isHindi } = useI18n();
  const c = t.whatsappCentre;
  const locale = isHindi ? "hi-IN" : "en-IN";
  const { data, isLoading, isError } = useWhatsAppSentimentTrends(windowDays);

  if (isLoading) return <PanelLoading label={c.common.loading} />;
  if (isError || !data) return <PanelError label={c.common.error} />;

  const hasTrend = data.trend.some(
    (d) => d.positive + d.neutral + d.negative + d.frustrated > 0,
  );

  return (
    <div className="space-y-5">
      <Panel title={c.sentiment.title} subtitle={c.sentiment.subtitle}>
        {hasTrend ? (
          <AreaChart
            data={data.trend.map((d) => ({ label: d.date, value: d.avg_score + 1 }))}
            color="#0d9488"
          />
        ) : (
          <PanelEmpty label={c.overview.noData} />
        )}
      </Panel>

      <Panel title={c.sentiment.heatmap} subtitle={c.sentiment.heatmapSub}>
        <Heatmap
          mode="sentiment"
          weekdayLabels={c.sentiment.weekdays}
          data={data.heatmap.map((h) => ({
            weekday: h.weekday,
            hour: h.hour,
            count: h.count,
            value: h.avg_score,
          }))}
        />
      </Panel>

      <Panel title={c.sentiment.flagged} subtitle={c.sentiment.flaggedSub}>
        {data.flagged.length === 0 ? (
          <PanelEmpty label={c.sentiment.noFlagged} />
        ) : (
          <ul className="divide-y">
            {data.flagged.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
                <AlertTriangle
                  className="h-4 w-4 shrink-0 text-amber-500"
                  aria-hidden
                />
                <span className="font-medium tabular-nums">{row.wa_id_masked}</span>
                <SentimentBadge sentiment={row.sentiment} />
                {row.primary_intent && (
                  <Badge variant="outline">{row.primary_intent}</Badge>
                )}
                <span className="ml-auto text-xs text-muted-foreground">
                  {formatDateTime(row.last_message_at, locale)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
