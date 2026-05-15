/**
 * Drug-interaction panel — Phase 3 AI feature.
 *
 * Two surfaces use this component:
 *   1. **AI Co-Pilot sidebar** (in the patient canvas) — exploratory
 *      "what if I add Drug X?" checks before any prescription is drafted.
 *   2. **Prescription builder** (Phase 4) — automatic check that re-runs
 *      whenever drug names change, surfaced via `InteractionResultCard`.
 *
 * Behaviour
 * ---------
 * - User types comma-separated drug names.
 * - "Run Check" POSTs `/api/doctor/ai/drug-interaction` with the new
 *   drugs and the patient's active medications + known allergies.
 * - Result renders in three sections: allergy conflicts (red, MAJOR-first),
 *   interactions (severity-coloured), and an AI recommendation. An overall
 *   risk pill (HIGH / MEDIUM / LOW / NONE) sits at the top.
 *
 * Returned data is the same `DrugInteractionResult` schema used by the
 * prescription builder, so the two surfaces stay in sync.
 */

"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  AlertCircle, AlertTriangle, CheckCircle2, Loader2, ShieldAlert, ShieldCheck, Sparkles,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  doctorAiApi,
  type DrugInteractionRequest,
  type DrugInteractionResult,
  type DrugInteractionRisk,
  type DrugInteractionSeverity,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { AIStatusBadge } from "./AIStatusBadge";

const RISK_STYLE: Record<DrugInteractionRisk, { dot: string; pill: string; icon: typeof ShieldCheck }> = {
  HIGH:   { dot: "bg-rose-500",    pill: "bg-rose-100 text-rose-700",       icon: ShieldAlert },
  MEDIUM: { dot: "bg-amber-500",   pill: "bg-amber-100 text-amber-700",     icon: AlertTriangle },
  LOW:    { dot: "bg-emerald-500", pill: "bg-emerald-100 text-emerald-700", icon: CheckCircle2 },
  NONE:   { dot: "bg-emerald-500", pill: "bg-emerald-50 text-emerald-700",  icon: ShieldCheck },
};

const SEVERITY_VARIANT: Record<DrugInteractionSeverity, "destructive" | "warning" | "outline"> = {
  MAJOR:    "destructive",
  MODERATE: "warning",
  MINOR:    "outline",
};

interface DrugInteractionPanelProps {
  patientId: string;
  /** Pre-fills the new-drugs input. */
  initialDrugs?: string[];
}

export function DrugInteractionPanel({ patientId, initialDrugs }: DrugInteractionPanelProps) {
  const { t } = useI18n();
  const [drugsInput, setDrugsInput] = useState((initialDrugs ?? []).join(", "));
  const [error, setError] = useState("");

  const mutation = useMutation({
    mutationFn: (body: DrugInteractionRequest) => doctorAiApi.checkDrugInteraction(body),
    onError: () => setError("Could not check interactions."),
    onSuccess: () => setError(""),
  });

  function run() {
    const drugs = drugsInput
      .split(/[,\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (drugs.length === 0) {
      setError(t.doctor.ai.drugs.empty);
      return;
    }
    setError("");
    mutation.mutate({ patient_id: patientId, new_drugs: drugs });
  }

  const result: DrugInteractionResult | undefined = mutation.data;
  const RiskIcon = result ? RISK_STYLE[result.overall_risk].icon : ShieldCheck;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <AIStatusBadge variant="subtle" />
      </div>

      <div className="space-y-1.5">
        <label className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          {t.doctor.ai.drugs.newDrugsLabel}
        </label>
        <Input
          value={drugsInput}
          onChange={(e) => setDrugsInput(e.target.value)}
          placeholder={t.doctor.ai.drugs.newDrugsPlaceholder}
          className="text-xs"
          disabled={mutation.isPending}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              run();
            }
          }}
        />
      </div>

      <Button
        onClick={run}
        disabled={mutation.isPending}
        className="w-full bg-primary hover:bg-primary/90"
        size="sm"
      >
        {mutation.isPending ? (
          <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />
        ) : (
          <Sparkles className="h-3.5 w-3.5 mr-1.5" aria-hidden />
        )}
        {mutation.isPending ? t.doctor.ai.drugs.running : t.doctor.ai.drugs.run}
      </Button>

      {error && (
        <p className="text-xs text-destructive flex items-center gap-1.5" role="alert">
          <AlertCircle className="h-3.5 w-3.5" aria-hidden />
          {error}
        </p>
      )}

      {result && (
        <div className="space-y-3 pt-1">
          {/* Overall risk */}
          <div
            className={cn(
              "flex items-center gap-2 rounded-md px-3 py-2 text-xs font-medium",
              RISK_STYLE[result.overall_risk].pill
            )}
          >
            <RiskIcon className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>{t.doctor.ai.drugs.risk[result.overall_risk]}</span>
          </div>

          {/* Allergy conflicts */}
          {result.allergy_conflicts.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-[11px] font-bold uppercase tracking-wider text-rose-700">
                {t.doctor.ai.drugs.sectionAllergies}
              </p>
              <ul className="space-y-1.5">
                {result.allergy_conflicts.map((c, i) => (
                  <li
                    key={i}
                    className="flex items-start gap-2 rounded-md bg-rose-50 border border-rose-200 px-2.5 py-2 text-xs text-rose-900"
                  >
                    <AlertTriangle className="h-3.5 w-3.5 text-rose-600 shrink-0 mt-0.5" aria-hidden />
                    <div className="min-w-0">
                      <p className="font-semibold">
                        {c.drug} ↔ {c.allergy}
                      </p>
                      <Badge variant={SEVERITY_VARIANT[c.severity]} className="mt-1 text-[10px]">
                        {t.doctor.ai.drugs.severity[c.severity]}
                      </Badge>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Interactions */}
          {result.interactions.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                {t.doctor.ai.drugs.sectionInteractions}
              </p>
              <ul className="space-y-1.5">
                {result.interactions.map((it, i) => (
                  <li
                    key={i}
                    className="rounded-md border bg-muted/40 px-2.5 py-2 text-xs"
                  >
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

          {result.interactions.length === 0 && result.allergy_conflicts.length === 0 && (
            <p className="text-xs text-emerald-700 inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
              {t.doctor.ai.drugs.noFindings}
            </p>
          )}

          {/* Recommendation */}
          <div className="rounded-md border-l-2 border-primary/40 bg-primary/5 px-3 py-2 text-xs">
            <p className="font-semibold text-[10px] uppercase tracking-wider text-primary mb-1">
              {t.doctor.ai.drugs.recommendation}
            </p>
            <p className="leading-relaxed">{result.recommendation}</p>
          </div>
        </div>
      )}
    </div>
  );
}
