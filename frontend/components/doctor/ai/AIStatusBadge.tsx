"use client";

import { Sparkles } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

interface AIStatusBadgeProps {
  variant?: "default" | "subtle";
  className?: string;
}

/**
 * Universal "AI-generated — review required" pill. Surfaces wherever AI
 * output is rendered so clinicians always know what's machine-produced.
 */
export function AIStatusBadge({ variant = "default", className }: AIStatusBadgeProps) {
  const { t } = useI18n();
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold tracking-wide",
        variant === "subtle"
          ? "bg-primary/5 text-primary border border-primary/20"
          : "bg-primary/10 text-primary border border-primary/30",
        className
      )}
    >
      <Sparkles className="h-3 w-3" aria-hidden />
      {t.doctor.ai.review.badge}
    </span>
  );
}
