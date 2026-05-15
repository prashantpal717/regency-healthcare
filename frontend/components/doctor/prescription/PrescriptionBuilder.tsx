/**
 * Prescription builder — Phase 4 multi-drug prescription authoring.
 *
 * Renders a stack of `DrugRow` rows (drug name, dose, frequency, route,
 * duration, instructions) with add / remove controls, plus an inline
 * drug-interaction check that re-runs ~600 ms after the last drug-name
 * change.
 *
 * Workflow
 * --------
 * 1. Doctor adds one or more drugs (autocomplete via `DrugSearchInput`).
 * 2. As soon as any drug has a non-empty name, a debounced
 *    `POST /api/doctor/ai/drug-interaction` runs against the patient's
 *    current medications and allergies. Result renders in
 *    `InteractionResultCard` (overall risk pill + allergy conflicts +
 *    interactions list + AI recommendation).
 * 3. Doctor enters diagnosis text and optional ICD-10 codes.
 * 4. "Sign Prescription" calls `POST /api/doctor/prescriptions` then
 *    `PATCH /api/doctor/prescriptions/{id}/sign` in sequence. The cached
 *    interaction result is persisted on the prescription for audit.
 *
 * The print/PDF flow is handled by `PrescriptionPDFButton` after signing.
 *
 * Validation
 * ----------
 * - At least one drug is required.
 * - Every drug must have name + dose + frequency + duration. Route and
 *   instructions are optional.
 * - End-of-form errors render inline above the action buttons.
 */

"use client";

import { useCallback, useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle, FileSignature, Loader2, Plus, Sparkles, X,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  doctorAiApi, prescriptionsApi,
  type DrugInteractionResult, type PrescriptionDrug, type Prescription,
} from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DrugRow } from "./DrugRow";
import { InteractionResultCard } from "./InteractionResultCard";

const EMPTY_DRUG: PrescriptionDrug = {
  name: "", dose: "", frequency: "", route: "ORAL", duration: "", instructions: "",
};

interface PrescriptionBuilderProps {
  patientId: string;
  patientName?: string;
  onCancel: () => void;
  onSigned?: (rx: Prescription) => void;
}

function isDrugComplete(d: PrescriptionDrug): boolean {
  return !!(d.name.trim() && d.dose.trim() && d.frequency.trim() && d.duration.trim());
}

export function PrescriptionBuilder({
  patientId, patientName, onCancel, onSigned,
}: PrescriptionBuilderProps) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const [drugs, setDrugs] = useState<PrescriptionDrug[]>([{ ...EMPTY_DRUG }]);
  const [diagnosis, setDiagnosis] = useState("");
  const [icd10Input, setIcd10Input] = useState("");
  const [interaction, setInteraction] = useState<DrugInteractionResult | null>(null);
  const [interactionLoading, setInteractionLoading] = useState(false);
  const [error, setError] = useState("");

  const updateDrug = (i: number, next: PrescriptionDrug) =>
    setDrugs((arr) => arr.map((d, idx) => (idx === i ? next : d)));
  const addDrug = () => setDrugs((arr) => [...arr, { ...EMPTY_DRUG }]);
  const removeDrug = (i: number) =>
    setDrugs((arr) => (arr.length === 1 ? arr : arr.filter((_, idx) => idx !== i)));

  // Debounced interaction check whenever drug names change.
  const completeDrugs = drugs.filter((d) => d.name.trim().length > 0);
  const drugNames = completeDrugs.map((d) => d.name).join("|");

  const runInteractions = useCallback(async () => {
    if (completeDrugs.length === 0) {
      setInteraction(null);
      return;
    }
    setInteractionLoading(true);
    try {
      const res = await doctorAiApi.checkDrugInteraction({
        patient_id: patientId,
        new_drugs: completeDrugs.map((d) => d.name),
      });
      setInteraction(res);
    } catch {
      // Quietly drop — recheck button is always available.
      setInteraction(null);
    } finally {
      setInteractionLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patientId, drugNames]);

  useEffect(() => {
    const handle = setTimeout(runInteractions, 600);
    return () => clearTimeout(handle);
  }, [runInteractions]);

  const saveAndSign = useMutation({
    mutationFn: async (): Promise<Prescription> => {
      const created = await prescriptionsApi.create({
        patient_id: patientId,
        drugs: completeDrugs,
        diagnosis: diagnosis.trim(),
        icd10_codes: icd10Input
          .split(/[,\n]/)
          .map((s) => s.trim().toUpperCase())
          .filter(Boolean),
        interaction_result: interaction,
      });
      return prescriptionsApi.sign(created.id);
    },
    onSuccess: (rx) => {
      qc.invalidateQueries({ queryKey: ["doctor", "prescriptions", patientId] });
      qc.invalidateQueries({ queryKey: ["doctor", "prescriptions"] });
      onSigned?.(rx);
    },
    onError: () => setError("Could not sign the prescription. Please try again."),
  });

  function handleSign(e: React.FormEvent) {
    e.preventDefault();
    if (completeDrugs.length === 0) {
      setError(t.doctor.prescription.noDrugs);
      return;
    }
    if (completeDrugs.some((d) => !isDrugComplete(d))) {
      setError(t.doctor.prescription.requiredFields);
      return;
    }
    setError("");
    saveAndSign.mutate();
  }

  return (
    <Card className="ring-1 ring-emerald-500/20">
      <CardContent className="p-4 sm:p-5 space-y-4">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b">
          <div className="flex items-center gap-2 min-w-0">
            <FileSignature className="h-4 w-4 text-emerald-700" aria-hidden />
            <p className="text-sm font-semibold">{t.doctor.prescription.newRx}</p>
            {patientName && (
              <span className="text-xs text-muted-foreground truncate">
                · {patientName}
              </span>
            )}
          </div>
          <Button
            variant="ghost" size="icon"
            onClick={onCancel}
            disabled={saveAndSign.isPending}
            aria-label={t.doctor.prescription.cancel}
            className="h-7 w-7"
          >
            <X className="h-4 w-4" aria-hidden />
          </Button>
        </div>

        <form onSubmit={handleSign} className="space-y-4">
          {/* Drug rows */}
          <div className="space-y-3">
            {drugs.map((d, i) => (
              <DrugRow
                key={i}
                index={i}
                drug={d}
                onChange={(next) => updateDrug(i, next)}
                onRemove={() => removeDrug(i)}
                canRemove={drugs.length > 1}
              />
            ))}
            <Button
              type="button"
              variant="outline"
              onClick={addDrug}
              disabled={saveAndSign.isPending}
              className="w-full"
            >
              <Plus className="h-3.5 w-3.5 mr-1.5" aria-hidden />
              {t.doctor.prescription.addDrug}
            </Button>
          </div>

          {/* Interaction check */}
          {(completeDrugs.length > 0 || interaction || interactionLoading) && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground inline-flex items-center gap-1.5">
                  <Sparkles className="h-3 w-3 text-primary" aria-hidden />
                  {t.doctor.prescription.interactions}
                </p>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={runInteractions}
                  disabled={interactionLoading || completeDrugs.length === 0}
                  className="h-7 text-[11px]"
                >
                  {interactionLoading ? (
                    <Loader2 className="h-3 w-3 mr-1 animate-spin" aria-hidden />
                  ) : null}
                  {t.doctor.prescription.runInteractions}
                </Button>
              </div>
              <InteractionResultCard result={interaction} loading={interactionLoading} />
            </div>
          )}

          {/* Diagnosis + ICD-10 */}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                {t.doctor.prescription.diagnosis}
              </label>
              <Input
                value={diagnosis}
                onChange={(e) => setDiagnosis(e.target.value)}
                placeholder={t.doctor.prescription.diagnosisPlaceholder}
                className="text-sm"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                {t.doctor.prescription.icd10}
              </label>
              <Input
                value={icd10Input}
                onChange={(e) => setIcd10Input(e.target.value)}
                placeholder={t.doctor.prescription.icd10Placeholder}
                className="text-sm font-mono"
              />
            </div>
          </div>

          {error && (
            <p className="text-sm text-destructive flex items-center gap-1.5" role="alert">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden />
              {error}
            </p>
          )}

          <div className="flex flex-wrap justify-end gap-2 pt-2 border-t">
            <Button
              type="button"
              variant="ghost"
              onClick={onCancel}
              disabled={saveAndSign.isPending}
            >
              {t.doctor.prescription.cancel}
            </Button>
            <Button
              type="submit"
              disabled={saveAndSign.isPending}
              className="bg-emerald-600 hover:bg-emerald-700"
            >
              {saveAndSign.isPending ? (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              ) : (
                <FileSignature className="h-4 w-4 mr-2" aria-hidden />
              )}
              {t.doctor.prescription.sign}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
