"use client";

import { Check, Loader2, Pencil, X } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { AIStatusBadge } from "@/components/doctor/ai/AIStatusBadge";
import { cn } from "@/lib/utils";

interface AIOutputReviewProps {
  isStreaming: boolean;
  /** Disable the controls until the user does something meaningful (e.g. content present). */
  canAccept: boolean;
  onAccept: () => void;
  onReject: () => void;
  onEdit?: () => void;
  className?: string;
  children: React.ReactNode;
  /** Short label rendered next to the AI badge ("AI-generated SOAP Note"). */
  label: string;
}

/**
 * The mandatory human-in-the-loop wrapper around any AI-streamed output.
 *
 * Rules enforced by this component:
 *  - Children render the streaming content (caller controls the layout).
 *  - Accept / Edit / Reject buttons are exposed only AFTER streaming finishes.
 *  - Nothing here writes to the database — the parent's `onAccept` is the
 *    only path from AI output → persisted artefact.
 */
export function AIOutputReview({
  isStreaming, canAccept, onAccept, onReject, onEdit, className, children, label,
}: AIOutputReviewProps) {
  const { t } = useI18n();

  return (
    <div
      className={cn(
        "rounded-xl border ring-1 ring-primary/15 bg-gradient-to-br from-primary/5 to-background p-4 space-y-3",
        className
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <AIStatusBadge variant="subtle" />
          <span className="text-xs font-medium text-muted-foreground truncate">
            {label}
          </span>
        </div>
        {isStreaming && (
          <span className="inline-flex items-center gap-1 text-[11px] text-primary font-medium">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
            …
          </span>
        )}
      </div>

      <div aria-live="polite">{children}</div>

      <div className="flex flex-wrap gap-2 justify-end pt-2 border-t border-primary/10">
        <Button
          variant="ghost"
          size="sm"
          onClick={onReject}
          disabled={isStreaming}
        >
          <X className="h-3.5 w-3.5 mr-1.5" aria-hidden />
          {t.doctor.ai.review.reject}
        </Button>
        {onEdit && (
          <Button
            variant="outline"
            size="sm"
            onClick={onEdit}
            disabled={isStreaming || !canAccept}
          >
            <Pencil className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            {t.doctor.ai.review.edit}
          </Button>
        )}
        <Button
          size="sm"
          onClick={onAccept}
          disabled={isStreaming || !canAccept}
          className="bg-emerald-600 hover:bg-emerald-700"
        >
          <Check className="h-3.5 w-3.5 mr-1.5" aria-hidden />
          {t.doctor.ai.review.accept}
        </Button>
      </div>
    </div>
  );
}
