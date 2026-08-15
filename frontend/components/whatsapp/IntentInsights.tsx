"use client";

/**
 * Intents & Gaps tab.
 *
 * The unanswered-questions list is the highest-value panel in the portal and is
 * placed first for that reason: every other surface *describes* what the bot
 * did, while this one names the specific knowledge additions that would make it
 * better. Ranked by recurrence so the top row is always the best next thing to
 * teach Aria.
 */

import { HelpCircle, Repeat } from "lucide-react";

import { BarChart } from "@/components/analytics/charts";
import { Badge } from "@/components/ui/badge";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppIntents } from "@/lib/hooks/useWhatsAppAnalytics";

import { Panel, PanelEmpty, PanelError, PanelLoading, formatDateTime } from "./shared";

export function IntentInsights({ windowDays }: { windowDays: number }) {
  const { t, isHindi } = useI18n();
  const c = t.whatsappCentre;
  const locale = isHindi ? "hi-IN" : "en-IN";
  const { data, isLoading, isError } = useWhatsAppIntents(windowDays);

  if (isLoading) return <PanelLoading label={c.common.loading} />;
  if (isError || !data) return <PanelError label={c.common.error} />;

  return (
    <div className="space-y-5">
      <Panel title={c.intents.unanswered} subtitle={c.intents.unansweredSub}>
        {data.unanswered.length === 0 ? (
          <PanelEmpty label={c.intents.noUnanswered} />
        ) : (
          <ul className="divide-y">
            {data.unanswered.map((q) => (
              <li key={q.question} className="flex items-start gap-3 py-3">
                <HelpCircle
                  className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground"
                  aria-hidden
                />
                <div className="min-w-0 flex-1">
                  <p className="text-sm">{q.question}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {c.intents.lastSeen}: {formatDateTime(q.last_seen_at, locale)}
                  </p>
                </div>
                <Badge variant="secondary" className="shrink-0 gap-1">
                  <Repeat className="h-3 w-3" aria-hidden />
                  {q.occurrences}× {c.intents.occurrences}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={c.intents.topIntents}>
          {data.top_intents.length ? (
            <BarChart
              data={data.top_intents.map((d) => ({ label: d.label, value: d.count }))}
            />
          ) : (
            <PanelEmpty label={c.overview.noIntents} />
          )}
        </Panel>

        <Panel title={c.intents.topTopics}>
          {data.top_topics.length ? (
            <BarChart
              data={data.top_topics.map((d) => ({ label: d.label, value: d.count }))}
            />
          ) : (
            <PanelEmpty label={c.overview.noIntents} />
          )}
        </Panel>
      </div>
    </div>
  );
}
