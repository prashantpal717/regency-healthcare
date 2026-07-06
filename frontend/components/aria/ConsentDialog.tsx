"use client";

/**
 * ConsentDialog — DPDP-compliant inline consent card.
 *
 * Rendered inline inside the transcript (not as a modal) so the user can
 * read the question in context. Visual style mirrors the home-page hero
 * cards: glass card with cyan border and a tiny shield badge.
 */

import { Shield, Check, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

export function ConsentDialog({
  onAccept,
  onDecline,
}: {
  onAccept: () => void;
  onDecline: () => void;
}) {
  const { t, isHindi } = useI18n();
  const c = t.aria.consent;

  return (
    <div
      role="dialog"
      aria-modal="false"
      aria-label={c.title}
      className={cn(
        // Phase 4 — dropped `backdrop-blur-md` (stacked on `AriaWidget`'s
        // own glass layer). The dark-mode stops were translucent enough
        // (60–80%) that the blur was doing real work there — bumped both
        // to 90%+ so dropping it doesn't read as a dark-mode regression.
        "mx-2 my-1.5 rounded-2xl border-2 border-cyan-300/60",
        "bg-gradient-to-br from-cyan-50/95 via-white/90 to-violet-50/95",
        "dark:from-cyan-950/90 dark:via-slate-900/95 dark:to-violet-950/90",
        "p-2.5 shadow-md animate-in fade-in slide-in-from-bottom-2 duration-400",
      )}
    >
      <div className="flex items-start gap-2">
        <div className="h-6 w-6 rounded-full bg-cyan-500/15 flex items-center justify-center shrink-0">
          <Shield className="h-3 w-3 text-cyan-600" aria-hidden />
        </div>
        <div className="min-w-0">
          <p className={cn("text-[11px] font-bold text-foreground", isHindi && "font-hindi")}>
            {c.title}
          </p>
          <p className={cn("mt-0.5 text-[10px] leading-snug text-muted-foreground", isHindi && "font-hindi")}>
            {c.body}
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Button
              size="sm"
              className="h-6 gap-1 bg-cyan-600 hover:bg-cyan-700 text-white text-[10px] px-2"
              onClick={onAccept}
            >
              <Check className="h-2.5 w-2.5" aria-hidden />
              {c.accept}
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="h-6 gap-1 text-[10px] px-2"
              onClick={onDecline}
            >
              <X className="h-2.5 w-2.5" aria-hidden />
              {c.decline}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
