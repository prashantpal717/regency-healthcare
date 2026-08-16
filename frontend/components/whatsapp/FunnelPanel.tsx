"use client";

/** Funnels tab — where patients drop out of the WhatsApp booking flow. */

import { FunnelChart } from "@/components/analytics/charts";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppFunnels } from "@/lib/hooks/useWhatsAppAnalytics";

import { Panel, PanelEmpty, PanelError, PanelLoading } from "./shared";

export function FunnelPanel({ windowDays }: { windowDays: number }) {
  const { t } = useI18n();
  const c = t.whatsappCentre;
  const { data, isLoading, isError } = useWhatsAppFunnels(windowDays);

  if (isLoading) return <PanelLoading label={c.common.loading} />;
  if (isError || !data) return <PanelError label={c.common.error} />;

  const hasActivity = data.booking_funnel.some((s) => s.count > 0);

  return (
    <Panel title={c.funnels.title} subtitle={c.funnels.subtitle}>
      {hasActivity ? (
        <FunnelChart steps={data.booking_funnel} dropOffLabel={c.funnels.dropOff} />
      ) : (
        <PanelEmpty label={c.funnels.empty} />
      )}
    </Panel>
  );
}
