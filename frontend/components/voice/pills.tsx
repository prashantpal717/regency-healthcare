"use client";

/**
 * Coloured status/outcome/sentiment pills for the Command Centre.
 *
 * Each resolves its label from the `commandCentre` i18n namespace and maps the
 * raw backend enum value to a Tailwind colour class. Unknown values fall back
 * to a neutral pill + the raw value so nothing renders blank.
 *
 * @module
 */

import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/hooks/useI18n";

function Pill({ label, className, dot }: { label: string; className: string; dot?: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium",
        className,
      )}
    >
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {label}
    </span>
  );
}

const STATUS_CLASS: Record<string, string> = {
  active: "bg-blue-100 text-blue-700",
  completed: "bg-emerald-100 text-emerald-700",
  dropped: "bg-amber-100 text-amber-700",
  failed: "bg-red-100 text-red-700",
  escalated: "bg-violet-100 text-violet-700",
};

export function StatusPill({ status }: { status: string }) {
  const { t } = useI18n();
  const labels = t.commandCentre.status as Record<string, string>;
  return (
    <Pill
      label={labels[status] ?? status}
      className={STATUS_CLASS[status] ?? "bg-muted text-muted-foreground"}
      dot={status === "active"}
    />
  );
}

const OUTCOME_CLASS: Record<string, string> = {
  resolved: "bg-emerald-100 text-emerald-700",
  escalated: "bg-violet-100 text-violet-700",
  dropped: "bg-amber-100 text-amber-700",
  failed: "bg-red-100 text-red-700",
  unknown: "bg-muted text-muted-foreground",
};

export function OutcomePill({ outcome }: { outcome: string | null }) {
  const { t } = useI18n();
  if (!outcome) return <span className="text-muted-foreground">—</span>;
  const labels = t.commandCentre.outcome as Record<string, string>;
  return (
    <Pill
      label={labels[outcome] ?? outcome}
      className={OUTCOME_CLASS[outcome] ?? "bg-muted text-muted-foreground"}
    />
  );
}

const SENTIMENT_CLASS: Record<string, string> = {
  positive: "bg-emerald-100 text-emerald-700",
  neutral: "bg-sky-100 text-sky-700",
  negative: "bg-red-100 text-red-700",
};

export function SentimentPill({ sentiment }: { sentiment: string | null }) {
  const { t } = useI18n();
  if (!sentiment) return <span className="text-muted-foreground">—</span>;
  const labels = t.commandCentre.sentiment as Record<string, string>;
  return (
    <Pill
      label={labels[sentiment] ?? sentiment}
      className={SENTIMENT_CLASS[sentiment] ?? "bg-muted text-muted-foreground"}
    />
  );
}

/** Small tag showing which grounding source a caller turn used. */
export function GroundingTag({ source }: { source: string | null }) {
  if (!source || source === "none") return null;
  const map: Record<string, string> = {
    kb: "bg-indigo-100 text-indigo-700",
    doctor_search: "bg-teal-100 text-teal-700",
    both: "bg-fuchsia-100 text-fuchsia-700",
  };
  return (
    <span className={cn("rounded px-1.5 py-0.5 text-[10px] font-medium", map[source] ?? "bg-muted text-muted-foreground")}>
      {source.replace("_", " ")}
    </span>
  );
}
