"use client";

/**
 * SubstitutionPanel — F8 Drug Substitution (B4)
 *
 * Shown inline on the dispense page whenever a checklist item has no
 * active batch (`!it.batch_id`). Pharmacist clicks "Suggest substitutes"
 * → ranked list from /orders/{id}/substitutions/suggest → they pick one
 * and click "Propose substitute" → POST /orders/{id}/substitutions → the
 * panel shows pending status and an approve/reject row for pharmacist-level
 * substitutions (generic ↔ brand). Therapeutic swaps that need a doctor are
 * flagged with a "Requires doctor approval" badge.
 *
 * Props
 * -----
 * - fulfillmentId: the PrescriptionFulfillment UUID
 * - item: the PharmacyOrderItem that has no batch
 * - hospitalId: filters suggestions to this hospital's stock (optional)
 * - onProposed: callback after a substitution is successfully proposed,
 *   so the parent can re-fetch order detail if needed
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowRightLeft, Check, ChevronDown, ChevronUp,
  Loader2, ShieldAlert, X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  pharmacyMvpSubstitutionApi,
  type PharmacyOrderItem,
  type PharmacySubstitutionSuggestion,
} from "@/lib/api";
import { cn } from "@/lib/utils";

interface Props {
  fulfillmentId: string;
  item: PharmacyOrderItem;
  hospitalId?: string;
  onProposed?: () => void;
}

function formatRupees(paise: number): string {
  return `₹${(paise / 100).toFixed(2)}`;
}

function DeltaChip({ deltaPaise }: { deltaPaise: number }) {
  if (deltaPaise === 0) return <span className="text-muted-foreground">+₹0</span>;
  const sign = deltaPaise > 0 ? "+" : "−";
  const abs = Math.abs(deltaPaise);
  const color = deltaPaise > 0 ? "text-rose-600" : "text-emerald-700";
  return (
    <span className={cn("font-medium", color)}>
      {sign}₹{(abs / 100).toFixed(2)}
    </span>
  );
}

function SubTypeChip({ subType, bioequivalent }: { subType: string; bioequivalent: boolean }) {
  const { t } = useI18n();
  const sm = t.pharmacyMvp.substitution;
  const label = bioequivalent
    ? sm.bioequivalent
    : subType === "generic"
      ? sm.generic
      : subType === "therapeutic"
        ? sm.therapeutic
        : subType;
  const variant = bioequivalent ? "success" : subType === "therapeutic" ? "warning" : "secondary";
  return <Badge variant={variant as "success" | "warning" | "secondary"} className="text-[10px]">{label}</Badge>;
}

export function SubstitutionPanel({ fulfillmentId, item, hospitalId, onProposed }: Props) {
  const { t, isHindi } = useI18n();
  const sm = t.pharmacyMvp.substitution;
  const queryClient = useQueryClient();

  // Can't suggest without a resolved drug_id (e.g. unmatched free-text item)
  if (!item.drug_id) {
    return (
      <p className="text-[10px] text-rose-600 mt-1 inline-flex items-center gap-1">
        <AlertTriangle className="h-3 w-3" aria-hidden />
        {sm.noBatchBanner}
      </p>
    );
  }

  const [open, setOpen] = useState(false);
  const [selectedDrugId, setSelectedDrugId] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [proposed, setProposed] = useState<{
    status: string;
    substitute_drug_name: string | null;
    doctor_review_required: boolean;
  } | null>(null);

  // Lazy-fetch suggestions only after the user expands the panel.
  const { data: suggestions, isLoading, isError } = useQuery({
    queryKey: ["pharmacy-mvp", "substitution-suggest", fulfillmentId, item.item_id],
    queryFn: () =>
      pharmacyMvpSubstitutionApi.suggest(
        fulfillmentId,
        item.drug_id!,
        item.quantity ?? 1,
      ),
    enabled: open && !proposed,
    staleTime: 60_000,
  });

  const proposeMutation = useMutation({
    mutationFn: () =>
      pharmacyMvpSubstitutionApi.propose(fulfillmentId, {
        prescription_item_id: item.item_id,
        substitute_drug_id: selectedDrugId!,
        reason: reason.trim() || undefined,
      }),
    onSuccess: (sub) => {
      setProposed({
        status: sub.status,
        substitute_drug_name: sub.substitute_drug_name,
        doctor_review_required: sub.doctor_review_required,
      });
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "order", fulfillmentId] });
      onProposed?.();
    },
  });

  // ── Already proposed ──────────────────────────────────────────────
  if (proposed) {
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 mt-2 space-y-1.5 text-sm">
        <div className="flex items-center gap-1.5 text-amber-800 font-medium">
          <ArrowRightLeft className="h-4 w-4" aria-hidden />
          {sm.proposed}: {proposed.substitute_drug_name}
        </div>
        {proposed.doctor_review_required && (
          <div className="flex items-center gap-1 text-[11px] text-amber-700">
            <ShieldAlert className="h-3.5 w-3.5" aria-hidden />
            {sm.pendingDoctor}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="mt-2">
      {/* Collapsed trigger */}
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center gap-1.5 rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700 font-medium hover:bg-rose-100 transition-colors"
      >
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden />
        <span className="flex-1 text-left">{sm.noBatchBanner}</span>
        <span className="text-rose-500 font-semibold">{sm.suggestButton}</span>
        {open ? (
          <ChevronUp className="h-3.5 w-3.5 shrink-0" aria-hidden />
        ) : (
          <ChevronDown className="h-3.5 w-3.5 shrink-0" aria-hidden />
        )}
      </button>

      {/* Expanded substitution list */}
      {open && (
        <div className="mt-1 rounded-lg border bg-card p-3 space-y-3">
          <p className="text-[11px] uppercase tracking-wider text-muted-foreground font-semibold">
            {sm.title}
          </p>

          {isLoading && (
            <div className="space-y-2">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          )}

          {isError && (
            <div className="flex items-center gap-2 text-rose-600 text-xs">
              <X className="h-3.5 w-3.5 shrink-0" aria-hidden />
              Could not load suggestions.
            </div>
          )}

          {suggestions && suggestions.length === 0 && (
            <p className={cn("text-xs text-muted-foreground text-center py-4", isHindi && "font-hindi")}>
              {sm.empty}
            </p>
          )}

          {suggestions && suggestions.length > 0 && (
            <div className="divide-y rounded-lg border overflow-hidden">
              {/* Table header */}
              <div className="grid grid-cols-[1fr_auto_auto_auto] gap-x-3 px-3 py-1.5 bg-muted/60 text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
                <span>{sm.tableHeader.drug}</span>
                <span className="text-right">{sm.tableHeader.stock}</span>
                <span className="text-right">{sm.tableHeader.price}</span>
                <span>{sm.tableHeader.type}</span>
              </div>

              {suggestions.map((s: PharmacySubstitutionSuggestion) => {
                const isSelected = selectedDrugId === s.drug_id;
                return (
                  <button
                    key={s.drug_id}
                    onClick={() => setSelectedDrugId(isSelected ? null : s.drug_id)}
                    className={cn(
                      "w-full grid grid-cols-[1fr_auto_auto_auto] gap-x-3 px-3 py-2.5 text-left text-xs transition-colors",
                      isSelected
                        ? "bg-primary/10 ring-1 ring-inset ring-primary/30"
                        : "hover:bg-muted/40",
                    )}
                  >
                    <div>
                      <span className="font-medium block leading-tight">
                        {isHindi && s.name_hi ? s.name_hi : s.name_en}
                      </span>
                      <span className="text-muted-foreground text-[10px]">
                        {s.generic_name} · {s.strength}
                        {s.brand_name ? ` (${s.brand_name})` : ""}
                      </span>
                      {s.doctor_review_required && (
                        <span className="flex items-center gap-1 text-[10px] text-amber-700 mt-0.5">
                          <ShieldAlert className="h-3 w-3" aria-hidden />
                          {sm.needsDoctor}
                        </span>
                      )}
                    </div>
                    <span className={cn(
                      "text-right font-mono text-[11px] self-center",
                      s.covers_required_qty ? "text-emerald-700" : "text-rose-600",
                    )}>
                      {s.available_qty}
                    </span>
                    <span className="text-right text-[11px] self-center">
                      <DeltaChip deltaPaise={s.price_delta_inr * 100} />
                    </span>
                    <span className="self-center">
                      <SubTypeChip subType={s.sub_type} bioequivalent={s.bioequivalent} />
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {/* Reason + propose CTA — only when an option is selected */}
          {selectedDrugId && (
            <div className="space-y-2 pt-1">
              <Input
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={sm.proposeReason}
                className="h-8 text-xs"
              />
              <div className="flex gap-2">
                <Button
                  size="sm"
                  className="flex-1 h-8 text-xs"
                  disabled={proposeMutation.isPending}
                  onClick={() => proposeMutation.mutate()}
                >
                  {proposeMutation.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" aria-hidden />
                  ) : (
                    <Check className="h-3.5 w-3.5 mr-1" aria-hidden />
                  )}
                  {sm.proposeAction}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-8 text-xs text-muted-foreground"
                  onClick={() => setSelectedDrugId(null)}
                >
                  {sm.close}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
