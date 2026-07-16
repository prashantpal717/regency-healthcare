"use client";

/**
 * Cross-portal "single pane of glass" tiles for the command centre:
 * service-line strip (lab / pharmacy / blood bank / staffing) and the
 * leadership finance-pulse card.
 *
 * Notes:
 * - Values are facility-scoped snapshots surfaced from the other portals'
 *   domains; each tile is a summary, not a worklist — staff drill into the
 *   owning portal for actions.
 *
 * @module
 */

import {
  Droplet, FlaskConical, IndianRupee, Pill, Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import type { OpsFinancePulse, OpsServiceLines } from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatInr, loadColor } from "./shared";

function ServiceTile({
  icon: Icon, title, value, sub, valueClass,
}: {
  icon: LucideIcon;
  title: string;
  value: string;
  sub: string;
  valueClass?: string;
}) {
  return (
    <div className="rounded-xl border bg-background p-4 transition-all hover:shadow-sm">
      <div className="flex items-center gap-2">
        <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
          <Icon className="h-3.5 w-3.5 text-primary" aria-hidden />
        </span>
        <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground truncate">
          {title}
        </p>
      </div>
      <p className={cn("mt-3 text-2xl font-bold tabular-nums leading-none", valueClass)}>
        {value}
      </p>
      <p className="text-xs text-muted-foreground mt-1.5">{sub}</p>
    </div>
  );
}

/** Lab / pharmacy / blood / staffing summary strip. */
export function ServiceLinesStrip({ lines }: { lines: OpsServiceLines }) {
  const { t } = useI18n();
  const s = t.operations.serviceLines;
  const labOver = lines.lab_tat_minutes > lines.lab_tat_target;
  const bloodSub = lines.blood_groups_low.length > 0
    ? `${s.bloodLow}: ${lines.blood_groups_low.join(", ")}`
    : s.bloodAllOk;

  return (
    <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4"
         role="list" aria-label={s.title}>
      <div role="listitem">
        <ServiceTile
          icon={FlaskConical}
          title={s.lab}
          value={`${lines.lab_tat_minutes} min`}
          sub={`${s.labTat} · ${s.labTarget} ${lines.lab_tat_target} min · ${lines.lab_pending} ${s.labPending}`}
          valueClass={labOver ? "text-amber-600" : "text-foreground"}
        />
      </div>
      <div role="listitem">
        <ServiceTile
          icon={Pill}
          title={s.pharmacy}
          value={`${lines.pharmacy_pending}`}
          sub={`${s.pharmacyPending} · ${lines.pharmacy_low_stock} ${s.pharmacyLowStock}`}
        />
      </div>
      <div role="listitem">
        <ServiceTile
          icon={Droplet}
          title={s.blood}
          value={`${lines.blood_units_total}`}
          sub={`${s.bloodUnits} · ${bloodSub}`}
          valueClass={lines.blood_groups_low.length > 0 ? "text-amber-600" : "text-foreground"}
        />
      </div>
      <div role="listitem">
        <ServiceTile
          icon={Users}
          title={s.staffing}
          value={`${lines.staff_on_duty}/${lines.staff_rostered}`}
          sub={`${s.staffOnDuty} · ${s.nurseRatio} ${lines.nurse_patient_ratio}`}
        />
      </div>
    </div>
  );
}

/** Leadership finance snapshot: revenue, collections, claims exposure. */
export function FinancePulseCard({ finance }: { finance: OpsFinancePulse }) {
  const { t } = useI18n();
  const f = t.operations.finance;
  const collectionColor = loadColor(100 - finance.collections_pct);

  return (
    <div className="rounded-xl border bg-background p-4">
      <div className="flex items-center gap-2">
        <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
          <IndianRupee className="h-3.5 w-3.5 text-primary" aria-hidden />
        </span>
        <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">
          {f.title}
        </p>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-3">
        <div>
          <p className="text-2xl font-bold tabular-nums leading-none">
            {formatInr(finance.revenue_today)}
          </p>
          <p className="text-xs text-muted-foreground mt-1.5">{f.revenueToday}</p>
        </div>
        <div>
          <p className={cn("text-2xl font-bold tabular-nums leading-none", collectionColor.text)}>
            {finance.collections_pct}%
          </p>
          <p className="text-xs text-muted-foreground mt-1.5">{f.collections}</p>
        </div>
        <div>
          <p className="text-2xl font-bold tabular-nums leading-none">
            {finance.pending_claims}
          </p>
          <p className="text-xs text-muted-foreground mt-1.5">
            {f.pendingClaims} · {formatInr(finance.claims_value)}
          </p>
        </div>
      </div>
    </div>
  );
}
