"use client";

/**
 * EmergencyOrderModal — F5 fast-track order creation.
 *
 * Three-section form:
 *   1. Patient picker (typeahead over /pharmacy/lookup/patients)
 *   2. Hospital picker (the 3 demo hospitals via hospitalsApi)
 *   3. Drug rows — repeatable: drug picker (typeahead) + qty + dosage
 *
 * On submit:
 *   - POST /pharmacy/orders/emergency → returns OrderDetail
 *   - Invalidate the lane queue so the red banner appears
 *   - Route to /pharmacy/dispense/{id} so the pharmacist can pick
 *     immediately
 *
 * Visual cue: red borders + red CTA so the form itself feels urgent.
 */

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, Loader2, Plus, Search, Trash2, X, Zap,
} from "lucide-react";

import {
  hospitalsApi, pharmacyMvpApi,
  type PharmacyDrugLookup, type PharmacyEmergencyItem, type PharmacyPatientLookup,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

interface Props {
  open: boolean;
  onClose: () => void;
}

interface DraftItem {
  drug: PharmacyDrugLookup | null;
  quantity: number;
  dosage: string;
  frequency: string;
}

const EMPTY_DRAFT: DraftItem = { drug: null, quantity: 1, dosage: "1 unit", frequency: "SOS" };

export function EmergencyOrderModal({ open, onClose }: Props) {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp.emergency;
  const router = useRouter();
  const queryClient = useQueryClient();

  const [selectedPatient, setSelectedPatient] = useState<PharmacyPatientLookup | null>(null);
  const [patientQ, setPatientQ] = useState("");
  const [hospitalId, setHospitalId] = useState<string>("");
  const [note, setNote] = useState("");
  const [items, setItems] = useState<DraftItem[]>([{ ...EMPTY_DRAFT }]);

  // Reset form whenever the modal closes so the next open starts clean.
  useEffect(() => {
    if (!open) {
      setSelectedPatient(null);
      setPatientQ("");
      setHospitalId("");
      setNote("");
      setItems([{ ...EMPTY_DRAFT }]);
    }
  }, [open]);

  // ── Lookups ────────────────────────────────────────────────────────
  const hospitalsQuery = useQuery({
    queryKey: ["public", "hospitals"],
    queryFn: hospitalsApi.list,
    enabled: open,
  });
  const patientsQuery = useQuery({
    queryKey: ["pharmacy-mvp", "lookup", "patients", patientQ],
    queryFn: () => pharmacyMvpApi.lookupPatients(patientQ || undefined),
    enabled: open && !selectedPatient,
  });

  // ── Submit ─────────────────────────────────────────────────────────
  const createMutation = useMutation({
    mutationFn: () => {
      if (!selectedPatient || !hospitalId) throw new Error("missing patient/hospital");
      const payload = {
        patient_id: selectedPatient.id,
        hospital_id: hospitalId,
        note: note || undefined,
        items: items
          .filter((it) => it.drug != null)
          .map<PharmacyEmergencyItem>((it) => ({
            drug_code: it.drug!.drug_code,
            quantity: it.quantity,
            dosage: it.dosage,
            frequency: it.frequency,
          })),
      };
      return pharmacyMvpApi.createEmergency(payload);
    },
    onSuccess: (order) => {
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "queue", "lanes"] });
      onClose();
      router.push(`/pharmacy/dispense/${order.fulfillment_id}`);
    },
  });

  const canSubmit = useMemo(() => {
    if (!selectedPatient) return false;
    if (!hospitalId) return false;
    const validItems = items.filter((it) => it.drug != null && it.quantity > 0);
    return validItems.length > 0;
  }, [selectedPatient, hospitalId, items]);

  const updateItem = (idx: number, patch: Partial<DraftItem>) =>
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)));
  const removeItem = (idx: number) =>
    setItems((prev) => prev.filter((_, i) => i !== idx));
  const addItem = () =>
    setItems((prev) => [...prev, { ...EMPTY_DRAFT }]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm p-2 sm:p-4 overflow-y-auto"
      onClick={onClose}
    >
      <Card
        className="w-full max-w-2xl border-2 border-rose-300 shadow-2xl shadow-rose-500/30"
        onClick={(e) => e.stopPropagation()}
      >
        <CardHeader className="pb-3 bg-gradient-to-r from-rose-600 to-red-600 text-white rounded-t-lg">
          <CardTitle className={cn("text-lg flex items-center justify-between", isHindi && "font-hindi")}>
            <span className="flex items-center gap-2">
              <Zap className="h-5 w-5" aria-hidden />
              {m.modalTitle}
            </span>
            <button onClick={onClose} aria-label={m.cancel} className="text-white/80 hover:text-white">
              <X className="h-4 w-4" aria-hidden />
            </button>
          </CardTitle>
          <p className={cn("text-xs text-white/85 mt-1", isHindi && "font-hindi")}>
            {m.modalSubtitle}
          </p>
        </CardHeader>

        <CardContent className="space-y-4 p-4 sm:p-5 max-h-[70vh] overflow-y-auto">
          {/* ── Patient picker ─────────────────────────────────── */}
          <div>
            <label className={cn("text-xs font-semibold uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
              {m.patient}
            </label>
            {selectedPatient ? (
              <div className="mt-1 flex items-center justify-between gap-2 rounded-md border bg-emerald-50 px-3 py-2">
                <div className="min-w-0">
                  <p className="text-sm font-semibold truncate">{selectedPatient.full_name}</p>
                  <p className="text-[11px] text-muted-foreground">{selectedPatient.mobile ?? "—"}</p>
                </div>
                <Button size="sm" variant="ghost" onClick={() => setSelectedPatient(null)}>
                  {m.removeDrug}
                </Button>
              </div>
            ) : (
              <div className="mt-1 space-y-1">
                <div className="relative">
                  <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                  <Input
                    value={patientQ}
                    onChange={(e) => setPatientQ(e.target.value)}
                    placeholder={m.patientPlaceholder}
                    className="h-8 pl-7 text-sm"
                  />
                </div>
                <div className="max-h-40 overflow-y-auto rounded border">
                  {patientsQuery.isLoading ? (
                    <p className="text-xs text-muted-foreground p-2">loading…</p>
                  ) : (
                    (patientsQuery.data ?? []).map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setSelectedPatient(p)}
                        className="w-full text-left px-2 py-1.5 text-sm hover:bg-muted border-b last:border-0"
                      >
                        <span className="font-medium">{p.full_name}</span>
                        <span className="text-[11px] text-muted-foreground ml-2">{p.mobile ?? "—"}</span>
                      </button>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>

          {/* ── Hospital picker ───────────────────────────────── */}
          <div>
            <label className={cn("text-xs font-semibold uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
              {m.hospital}
            </label>
            <select
              value={hospitalId}
              onChange={(e) => setHospitalId(e.target.value)}
              className="mt-1 w-full h-8 text-sm border rounded-md px-2 bg-background"
            >
              <option value="">—</option>
              {(hospitalsQuery.data ?? []).map((h) => (
                <option key={h.id} value={h.id}>{h.name} · {h.city}</option>
              ))}
            </select>
          </div>

          {/* ── Drug rows ─────────────────────────────────────── */}
          <div>
            <div className="flex items-center justify-between">
              <label className={cn("text-xs font-semibold uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
                Items
              </label>
              <Button size="sm" variant="ghost" onClick={addItem} className="h-6 text-[11px]">
                <Plus className="h-3 w-3 mr-1" aria-hidden />
                {m.addDrug}
              </Button>
            </div>
            <div className="space-y-2 mt-1">
              {items.map((it, idx) => (
                <DrugRow
                  key={idx}
                  draft={it}
                  onChange={(patch) => updateItem(idx, patch)}
                  onRemove={items.length > 1 ? () => removeItem(idx) : undefined}
                  isHindi={isHindi}
                  m={m}
                />
              ))}
            </div>
          </div>

          {/* ── Optional clinical note ────────────────────────── */}
          <div>
            <label className={cn("text-xs font-semibold uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
              {m.note}
            </label>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={2}
              className="mt-1 w-full text-sm border rounded-md p-2 bg-background"
            />
          </div>

          {createMutation.isError && (
            <div className="rounded-md bg-rose-50 border border-rose-200 p-2 flex items-start gap-2 text-rose-700 text-xs">
              <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden />
              <span>{(createMutation.error as Error).message ?? "Failed to create order"}</span>
            </div>
          )}

          <div className="flex gap-2 pt-1">
            <Button variant="outline" onClick={onClose} className="flex-1">
              {m.cancel}
            </Button>
            <Button
              disabled={!canSubmit || createMutation.isPending}
              onClick={() => createMutation.mutate()}
              className="flex-1 bg-rose-600 hover:bg-rose-700 text-white font-bold"
            >
              {createMutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden />
              ) : (
                <Zap className="h-4 w-4 mr-1" aria-hidden />
              )}
              {createMutation.isPending ? m.submitting : m.submit}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function DrugRow({
  draft, onChange, onRemove, isHindi, m,
}: {
  draft: DraftItem;
  onChange: (patch: Partial<DraftItem>) => void;
  onRemove?: () => void;
  isHindi: boolean;
  m: ReturnType<typeof useI18n>["t"]["pharmacyMvp"]["emergency"];
}) {
  const [q, setQ] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["pharmacy-mvp", "lookup", "drugs", q],
    queryFn: () => pharmacyMvpApi.lookupDrugs(q || undefined),
  });
  return (
    <div className="rounded-md border bg-muted/30 p-2 space-y-2">
      <div className="flex items-start gap-2">
        <div className="flex-1 min-w-0">
          {draft.drug ? (
            <div className="flex items-center justify-between gap-2 rounded bg-emerald-50 border border-emerald-200 px-2 py-1">
              <div className="min-w-0">
                <p className="text-sm font-medium truncate">{draft.drug.name_en}</p>
                <p className="text-[10px] text-muted-foreground font-mono">{draft.drug.drug_code}</p>
              </div>
              <Button size="sm" variant="ghost" onClick={() => onChange({ drug: null })}>
                {m.removeDrug}
              </Button>
            </div>
          ) : (
            <>
              <Input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder={m.drugCodePlaceholder}
                className="h-7 text-xs font-mono"
              />
              <div className="max-h-32 overflow-y-auto mt-1 rounded border bg-card">
                {isLoading ? (
                  <p className="text-xs text-muted-foreground p-1.5">loading…</p>
                ) : (
                  (data ?? []).slice(0, 6).map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => onChange({ drug: d })}
                      className="w-full text-left px-2 py-1 text-xs hover:bg-muted border-b last:border-0"
                    >
                      <span className="font-medium">{d.name_en}</span>
                      <span className="text-[10px] text-muted-foreground ml-1 font-mono">{d.drug_code}</span>
                    </button>
                  ))
                )}
              </div>
            </>
          )}
        </div>
        {onRemove && (
          <Button size="sm" variant="ghost" onClick={onRemove}>
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
          </Button>
        )}
      </div>
      {draft.drug && (
        <div className="grid grid-cols-3 gap-2">
          <div>
            <label className="text-[10px] text-muted-foreground">{m.quantity}</label>
            <Input
              type="number"
              min={1}
              value={draft.quantity}
              onChange={(e) => onChange({ quantity: Number(e.target.value) || 1 })}
              className="h-7 text-xs"
            />
          </div>
          <div>
            <label className="text-[10px] text-muted-foreground">{m.dosage}</label>
            <Input
              value={draft.dosage}
              onChange={(e) => onChange({ dosage: e.target.value })}
              className="h-7 text-xs"
            />
          </div>
          <div>
            <label className="text-[10px] text-muted-foreground">{m.frequency}</label>
            <Input
              value={draft.frequency}
              onChange={(e) => onChange({ frequency: e.target.value })}
              className="h-7 text-xs"
            />
          </div>
        </div>
      )}
    </div>
  );
}
