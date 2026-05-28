"use client";

/**
 * ValidationFindings — renders the 6-step pipeline outcome inline.
 *
 * Used by the dispense page (full check list) and by the queue card
 * (compact one-line summary via `compact={true}`).
 *
 * Visual rules
 * ------------
 * - `pass`  → emerald check
 * - `warn`  → amber triangle
 * - `fail`  → rose X
 * - critical severity inside `fail` adds a bold red border
 * - drug_interaction findings show the severity chip ("HIGH", "MOD")
 */

import { AlertTriangle, Check, ShieldAlert, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import type {
  PharmacyValidationFinding,
  PharmacyValidationResult,
} from "@/lib/api";
import { cn } from "@/lib/utils";

interface Props {
  status: "passed" | "warned" | "flagged" | "invalid" | string;
  findings: PharmacyValidationFinding[];
  seniorReviewRequired?: boolean;
  /** If set, renders a "Re-validate" button that calls `onRevalidate`. */
  onRevalidate?: () => void;
  isRevalidating?: boolean;
  /** True = single-line compact mode for the queue card chip. */
  compact?: boolean;
  className?: string;
}

const RESULT_ICON: Record<PharmacyValidationResult, React.ComponentType<{ className?: string }>> = {
  pass: Check,
  warn: AlertTriangle,
  fail: X,
};

const RESULT_COLOR: Record<PharmacyValidationResult, string> = {
  pass: "text-emerald-600 bg-emerald-50",
  warn: "text-amber-600 bg-amber-50",
  fail: "text-rose-600 bg-rose-50",
};

const STATUS_COLOR: Record<string, string> = {
  passed:  "bg-emerald-50 text-emerald-700 border-emerald-200",
  warned:  "bg-amber-50 text-amber-700 border-amber-200",
  flagged: "bg-rose-50 text-rose-700 border-rose-200",
  invalid: "bg-rose-100 text-rose-800 border-rose-300",
};

export function ValidationFindings({
  status, findings, seniorReviewRequired,
  onRevalidate, isRevalidating, compact, className,
}: Props) {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp.validation;

  const statusLabel =
    status === "passed"  ? m.statusPassed  :
    status === "warned"  ? m.statusWarned  :
    status === "flagged" ? m.statusFlagged :
    status === "invalid" ? m.statusInvalid :
    status;

  if (compact) {
    // One-line summary used inside the queue card.
    const failCount = findings.filter((f) => f.result === "fail").length;
    const warnCount = findings.filter((f) => f.result === "warn").length;
    if (status === "passed") return null;
    return (
      <div className={cn("inline-flex items-center gap-1 text-[10px]", className)}>
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 border font-medium",
            STATUS_COLOR[status] ?? "bg-muted text-muted-foreground border-border",
          )}
        >
          {failCount > 0 ? (
            <X className="h-2.5 w-2.5" aria-hidden />
          ) : warnCount > 0 ? (
            <AlertTriangle className="h-2.5 w-2.5" aria-hidden />
          ) : (
            <Check className="h-2.5 w-2.5" aria-hidden />
          )}
          {statusLabel}
        </span>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "rounded-xl border bg-card p-3 space-y-2.5",
        STATUS_COLOR[status]?.replace(/text-\S+/g, "").replace(/bg-\S+/g, ""),
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <p className={cn("text-xs font-bold uppercase tracking-wider", isHindi && "font-hindi")}>
            {m.title}
          </p>
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded-full px-2 py-0.5 border text-[10px] font-semibold",
              STATUS_COLOR[status] ?? "bg-muted text-muted-foreground border-border",
            )}
          >
            {statusLabel}
          </span>
          {seniorReviewRequired && (
            <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-semibold">
              <ShieldAlert className="h-3 w-3" aria-hidden />
              {m.seniorReview}
            </span>
          )}
        </div>
        {onRevalidate && (
          <Button
            size="sm"
            variant="ghost"
            onClick={onRevalidate}
            disabled={isRevalidating}
            className="h-6 text-[10px]"
          >
            {isRevalidating ? m.revalidating : m.revalidate}
          </Button>
        )}
      </div>

      <ul className="space-y-1.5">
        {findings.map((f, i) => {
          const Icon = RESULT_ICON[f.result];
          return (
            <li
              key={`${f.step}-${i}`}
              className={cn(
                "flex items-start gap-2 rounded-md px-2 py-1.5",
                RESULT_COLOR[f.result],
                f.severity === "critical" && "ring-1 ring-rose-400",
              )}
            >
              <Icon className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden />
              <div className="min-w-0 flex-1 text-[11px]">
                <p className="font-semibold flex items-center gap-1.5 flex-wrap">
                  <span className={isHindi ? "font-hindi" : undefined}>
                    {isHindi ? f.title_hi : f.title_en}
                  </span>
                  {f.severity && f.step === "drug_interaction" && (
                    <span className={cn(
                      "inline-flex items-center rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide",
                      f.severity === "critical" || f.severity === "high"
                        ? "bg-rose-200 text-rose-900"
                        : f.severity === "moderate"
                          ? "bg-amber-200 text-amber-900"
                          : "bg-emerald-200 text-emerald-900",
                    )}>
                      {f.severity}
                    </span>
                  )}
                </p>
                <p className={cn("text-foreground/80 leading-snug", isHindi && "font-hindi")}>
                  {isHindi ? f.message_hi : f.message_en}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
