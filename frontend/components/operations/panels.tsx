"use client";

/**
 * Command-centre panels: cross-facility network band and patient-flow funnel.
 *
 * Key responsibilities:
 * - `<NetworkBand>` — one tile per facility with headline stats; clicking a
 *   tile switches the whole dashboard to that facility (leadership drill-in).
 * - `<FlowFunnel>` — today's OPD → discharge funnel with stage conversion.
 *
 * Notes:
 * - Funnel bars encode one measure, so they use a single hue (brand blue)
 *   at graded strength — status colors stay reserved for severity.
 *
 * @module
 */

import { Building2 } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import type { OpsFlowStage, OpsNetworkFacility } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SEVERITY_STYLES } from "./shared";

// ── Network overview band ─────────────────────────────────────────────────────

function NetworkTile({
  facility, active, onSelect,
}: {
  facility: OpsNetworkFacility;
  active: boolean;
  onSelect: (id: string) => void;
}) {
  const { t } = useI18n();
  const sev = SEVERITY_STYLES[facility.status];
  return (
    <button
      onClick={() => onSelect(facility.facility_id)}
      aria-pressed={active}
      className={cn(
        "text-left rounded-xl border bg-background p-4 transition-all hover:shadow-md hover:-translate-y-0.5",
        active ? "ring-2 ring-primary/40 border-primary/30" : "hover:ring-1 hover:ring-primary/20"
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-semibold truncate">{facility.city}</p>
        <span className={cn("h-2.5 w-2.5 rounded-full shrink-0", sev.dot)}
              aria-label={t.operations.alertLevel[facility.status]} />
      </div>
      <p className="mt-2 text-3xl font-bold tabular-nums leading-none">
        {facility.occupancy_pct}
        <span className="text-base font-semibold text-muted-foreground">%</span>
      </p>
      <p className="text-[11px] text-muted-foreground mt-1">{t.operations.network.occupancy}</p>
      <dl className="mt-3 grid grid-cols-3 gap-1 text-center">
        <div>
          <dt className="text-[10px] text-muted-foreground">{t.operations.network.icuFree}</dt>
          <dd className="text-sm font-semibold tabular-nums">{facility.icu_free}</dd>
        </div>
        <div>
          <dt className="text-[10px] text-muted-foreground">{t.operations.network.opdWaiting}</dt>
          <dd className="text-sm font-semibold tabular-nums">{facility.opd_waiting}</dd>
        </div>
        <div>
          <dt className="text-[10px] text-muted-foreground">{t.operations.network.criticalAlerts}</dt>
          <dd className={cn(
            "text-sm font-semibold tabular-nums",
            facility.critical_alerts > 0 ? "text-red-600" : "text-foreground"
          )}>
            {facility.critical_alerts}
          </dd>
        </div>
      </dl>
    </button>
  );
}

/** All-facility strip at the top of the command centre. */
export function NetworkBand({
  facilities, activeId, onSelect,
}: {
  facilities: OpsNetworkFacility[];
  activeId: string;
  onSelect: (id: string) => void;
}) {
  const { t } = useI18n();
  return (
    <section aria-label={t.operations.network.title}>
      <div className="flex items-center gap-2 mb-3">
        <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
          <Building2 className="h-3.5 w-3.5 text-primary" aria-hidden />
        </span>
        <h2 className="text-sm font-semibold tracking-wide">{t.operations.network.title}</h2>
      </div>
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-3">
        {facilities.map((f) => (
          <NetworkTile
            key={f.facility_id}
            facility={f}
            active={f.facility_id === activeId}
            onSelect={onSelect}
          />
        ))}
      </div>
    </section>
  );
}

// ── Patient-flow funnel ───────────────────────────────────────────────────────

/** Single hue at graded strength — one measure, sequential encoding. */
const STAGE_OPACITY = [1, 0.85, 0.7, 0.55, 0.4];

export function FlowFunnel({ stages }: { stages: OpsFlowStage[] }) {
  const { t } = useI18n();
  const max = Math.max(...stages.map((s) => s.count), 1);
  const admitted = stages.find((s) => s.key === "admitted")?.count ?? 0;
  const arrivals = stages.find((s) => s.key === "arrivals")?.count ?? 0;
  const conversionPct = arrivals ? ((admitted / arrivals) * 100).toFixed(1) : "0";

  return (
    <div className="space-y-3">
      {stages.map((stage, i) => (
        <div key={stage.key} className="grid grid-cols-[6.5rem_1fr_3rem] items-center gap-3">
          <span className="text-xs font-medium text-muted-foreground truncate">
            {t.operations.flow.stages[stage.key]}
          </span>
          <div className="h-5 rounded-md bg-muted overflow-hidden">
            <div
              className="h-full rounded-md bg-primary transition-all duration-700"
              style={{
                width: `${(stage.count / max) * 100}%`,
                opacity: STAGE_OPACITY[i] ?? 0.4,
              }}
              role="img"
              aria-label={`${t.operations.flow.stages[stage.key]}: ${stage.count}`}
            />
          </div>
          <span className="text-sm font-semibold tabular-nums text-right">{stage.count}</span>
        </div>
      ))}
      <p className="text-xs text-muted-foreground pt-1">
        {t.operations.flow.conversion}: <span className="font-semibold text-foreground">{conversionPct}%</span>
      </p>
    </div>
  );
}
