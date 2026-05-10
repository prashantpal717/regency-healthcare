"use client";

import { Trash2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import type { PrescriptionDrug, DrugRoute } from "@/lib/api";
import { DrugSearchInput } from "./DrugSearchInput";

const ROUTES: DrugRoute[] = ["ORAL", "IV", "IM", "SC", "TOPICAL", "INHALATION", "OTHER"];

interface DrugRowProps {
  index: number;
  drug: PrescriptionDrug;
  onChange: (next: PrescriptionDrug) => void;
  onRemove: () => void;
  canRemove: boolean;
}

export function DrugRow({ index, drug, onChange, onRemove, canRemove }: DrugRowProps) {
  const { t } = useI18n();
  const update = <K extends keyof PrescriptionDrug>(key: K, value: PrescriptionDrug[K]) =>
    onChange({ ...drug, [key]: value });

  return (
    <div className="rounded-lg border bg-background p-3 sm:p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
          Drug #{index + 1}
        </p>
        {canRemove && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={onRemove}
            aria-label={t.doctor.prescription.drugFields.remove}
            className="h-7 w-7 text-muted-foreground hover:text-destructive"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
          </Button>
        )}
      </div>

      <div className="grid gap-2.5 sm:grid-cols-12">
        {/* Name (full width on small, 5 cols on large) */}
        <div className="sm:col-span-5 space-y-1">
          <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t.doctor.prescription.drugFields.name}
          </label>
          <DrugSearchInput
            value={drug.name}
            onChange={(v) => update("name", v)}
            placeholder={t.doctor.prescription.drugFields.namePlaceholder}
          />
        </div>

        {/* Dose */}
        <div className="sm:col-span-3 space-y-1">
          <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t.doctor.prescription.drugFields.dose}
          </label>
          <Input
            value={drug.dose}
            onChange={(e) => update("dose", e.target.value)}
            placeholder={t.doctor.prescription.drugFields.dosePlaceholder}
            className="text-sm"
          />
        </div>

        {/* Route */}
        <div className="sm:col-span-2 space-y-1">
          <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t.doctor.prescription.drugFields.route}
          </label>
          <Select
            value={drug.route}
            onValueChange={(v) => update("route", v as DrugRoute)}
          >
            <SelectTrigger className="h-10 text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ROUTES.map((r) => (
                <SelectItem key={r} value={r} className="text-sm">
                  {t.doctor.prescription.routes[r]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {/* Duration */}
        <div className="sm:col-span-2 space-y-1">
          <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t.doctor.prescription.drugFields.duration}
          </label>
          <Input
            value={drug.duration}
            onChange={(e) => update("duration", e.target.value)}
            placeholder={t.doctor.prescription.drugFields.durationPlaceholder}
            className="text-sm"
          />
        </div>

        {/* Frequency (full width on small, 5 cols on large) */}
        <div className="sm:col-span-5 space-y-1">
          <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t.doctor.prescription.drugFields.frequency}
          </label>
          <Input
            list={`freq-${index}`}
            value={drug.frequency}
            onChange={(e) => update("frequency", e.target.value)}
            placeholder={t.doctor.prescription.drugFields.frequencyPlaceholder}
            className="text-sm"
          />
          <datalist id={`freq-${index}`}>
            {t.doctor.prescription.frequencyPresets.map((f) => (
              <option key={f} value={f} />
            ))}
          </datalist>
        </div>

        {/* Instructions */}
        <div className="sm:col-span-7 space-y-1">
          <label className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t.doctor.prescription.drugFields.instructions}
          </label>
          <Input
            value={drug.instructions}
            onChange={(e) => update("instructions", e.target.value)}
            placeholder={t.doctor.prescription.drugFields.instructionsPlaceholder}
            className="text-sm"
          />
        </div>
      </div>
    </div>
  );
}
