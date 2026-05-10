"use client";

import { AlertCircle, AlertTriangle, CheckCircle2, ShieldAlert, ShieldCheck, Sparkles } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import {
  type DrugInteractionResult,
  type DrugInteractionRisk,
  type DrugInteractionSeverity,
} from "@/lib/api";
import { AIStatusBadge } from "@/components/doctor/ai/AIStatusBadge";

const RISK_STYLE: Record<DrugInteractionRisk, { pill: string; icon: typeof ShieldCheck }> = {
  HIGH:   { pill: "bg-rose-100 text-rose-700 border-rose-200",       icon: ShieldAlert },
  MEDIUM: { pill: "bg-amber-100 text-amber-700 border-amber-200",    icon: AlertTriangle },
  LOW:    { pill: "bg-emerald-100 text-emerald-700 border-emerald-200", icon: CheckCircle2 },
  NONE:   { pill: "bg-emerald-50 text-emerald-700 border-emerald-200",  icon: ShieldCheck },
};

const SEVERITY_VARIANT: Record<DrugInteractionSeverity, "destructive" | "warning" | "outline"> = {
  MAJOR: "destructive", MODERATE: "warning", MINOR: "outline",
};

interface InteractionResultCardProps {
  result: DrugInteractionResult | null;
  loading?: boolean;
  className?: string;
}

/**
 * Compact interactive-result display for inline use inside the prescription
 * builder. Shows the overall risk pill, allergy conflicts (red), interactions,
 * and the AI's recommendation.
 */
export function InteractionResultCard({ result, loading, className }: InteractionResultCardProps) {
  const { t } = useI18n();

  if (loading) {
    return (
      <div className={cn("rounded-md border bg-muted/40 px-3 py-2 text-xs text-muted-foreground", className)}>
        <Sparkles className="inline h-3.5 w-3.5 mr-1.5 animate-pulse text-primary" aria-hidden />
        {t.doctor.ai.drugs.running}
      </div>
    );
  }

  if (!result) {
    return null;
  }

  const RiskIcon = RISK_STYLE[result.overall_risk].icon;
  const hasAnything = result.interactions.length > 0 || result.allergy_conflicts.length > 0;

  return (
    <div className={cn("rounded-lg border bg-background p-3 sm:p-4 space-y-3", className)}>
      <div className="flex items-center justify-between gap-2">
        <AIStatusBadge variant="subtle" />
        <span
          className={cn(
            "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border",
            RISK_STYLE[result.overall_risk].pill
          )}
        >
          <RiskIcon className="h-3 w-3" aria-hidden />
          {t.doctor.ai.drugs.risk[result.overall_risk]}
        </span>
      </div>

      {result.allergy_conflicts.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-rose-700">
            {t.doctor.ai.drugs.sectionAllergies}
          </p>
          <ul className="space-y-1">
            {result.allergy_conflicts.map((c, i) => (
              <li key={i} className="flex items-start gap-2 rounded-md bg-rose-50 border border-rose-200 px-2.5 py-1.5 text-xs">
                <AlertTriangle className="h-3.5 w-3.5 text-rose-600 shrink-0 mt-0.5" aria-hidden />
                <span className="font-medium text-rose-900 flex-1">{c.drug} ↔ {c.allergy}</span>
                <Badge variant={SEVERITY_VARIANT[c.severity]} className="text-[10px]">
                  {t.doctor.ai.drugs.severity[c.severity]}
                </Badge>
              </li>
            ))}
          </ul>
        </div>
      )}

      {result.interactions.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
            {t.doctor.ai.drugs.sectionInteractions}
          </p>
          <ul className="space-y-1.5">
            {result.interactions.map((it, i) => (
              <li key={i} className="rounded-md border bg-muted/40 px-2.5 py-2 text-xs">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="font-semibold">{it.drugs.join(" + ")}</span>
                  <Badge variant={SEVERITY_VARIANT[it.severity]} className="text-[10px]">
                    {t.doctor.ai.drugs.severity[it.severity]}
                  </Badge>
                </div>
                <p className="text-muted-foreground leading-relaxed">{it.description}</p>
              </li>
            ))}
          </ul>
        </div>
      )}

      {!hasAnything && (
        <p className="text-xs text-emerald-700 inline-flex items-center gap-1.5">
          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
          {t.doctor.ai.drugs.noFindings}
        </p>
      )}

      <div className="rounded-md border-l-2 border-primary/40 bg-primary/5 px-3 py-2 text-xs">
        <p className="font-semibold text-[10px] uppercase tracking-wider text-primary mb-1">
          {t.doctor.ai.drugs.recommendation}
        </p>
        <p className="leading-relaxed">{result.recommendation}</p>
      </div>
    </div>
  );
}

InteractionResultCard.ErrorIcon = AlertCircle;
