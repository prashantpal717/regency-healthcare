"use client";

/**
 * Command Centre → Call History tab.
 *
 * Server-filtered call list (status / outcome / language) rendered through the
 * shared `DataTable` (client search + sort + pagination over the fetched page).
 * Clicking a caller opens the per-call drill-down dialog. All real data.
 *
 * @module
 */

import * as React from "react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { DataTable, type Column } from "@/components/analytics/DataTable";
import { useVoiceCalls } from "@/lib/hooks/useVoice";
import type { VoiceCallSummary } from "@/lib/api";
import { StatusPill, OutcomePill } from "./pills";
import { CallDetailDialog } from "./CallDetailDialog";
import { fmtDateTime, fmtDuration } from "./format";

const ANY = "any";

function FilterSelect({
  label, value, onChange, options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="h-9 w-[150px]">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

export function CallHistory() {
  const { t } = useI18n();
  const c = t.commandCentre;

  const [status, setStatus] = React.useState(ANY);
  const [outcome, setOutcome] = React.useState(ANY);
  const [language, setLanguage] = React.useState(ANY);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);

  const { data, isLoading } = useVoiceCalls({
    pageSize: 200,
    status: status === ANY ? undefined : status,
    outcome: outcome === ANY ? undefined : outcome,
    language: language === ANY ? undefined : language,
  });

  const rows = data?.items ?? [];

  const cols: Column<VoiceCallSummary>[] = [
    {
      key: "caller_msisdn_masked", header: c.calls.cols.caller, sortable: true,
      render: (r) => (
        <button
          onClick={() => setSelectedId(r.id)}
          className="font-medium text-primary transition-colors hover:underline"
        >
          {r.caller_msisdn_masked ?? "—"}
        </button>
      ),
    },
    { key: "started_at", header: c.calls.cols.started, sortable: true, className: "text-muted-foreground", render: (r) => fmtDateTime(r.started_at) },
    { key: "language", header: c.calls.cols.lang, sortable: true, render: (r) => <span className="uppercase">{r.language ?? "—"}</span> },
    { key: "status", header: c.calls.cols.status, sortable: true, render: (r) => <StatusPill status={r.status} /> },
    { key: "outcome", header: c.calls.cols.outcome, sortable: true, render: (r) => <OutcomePill outcome={r.outcome} /> },
    { key: "duration_seconds", header: c.calls.cols.duration, align: "right", sortable: true, render: (r) => fmtDuration(r.duration_seconds) },
    { key: "turn_count", header: c.calls.cols.turns, align: "right", sortable: true },
  ];

  const statusOpts = [
    { value: ANY, label: c.calls.any },
    ...(["active", "completed", "dropped", "failed", "escalated"] as const).map((s) => ({ value: s, label: (c.status as Record<string, string>)[s] })),
  ];
  const outcomeOpts = [
    { value: ANY, label: c.calls.any },
    ...(["resolved", "escalated", "dropped", "failed", "unknown"] as const).map((s) => ({ value: s, label: (c.outcome as Record<string, string>)[s] })),
  ];
  const langOpts = [
    { value: ANY, label: c.calls.any },
    { value: "hi", label: "हिन्दी" },
    { value: "en", label: "English" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3">
        <FilterSelect label={c.calls.filterStatus} value={status} onChange={setStatus} options={statusOpts} />
        <FilterSelect label={c.calls.filterOutcome} value={outcome} onChange={setOutcome} options={outcomeOpts} />
        <FilterSelect label={c.calls.filterLanguage} value={language} onChange={setLanguage} options={langOpts} />
      </div>

      {isLoading && !data ? (
        <p className="py-16 text-center text-sm text-muted-foreground">{c.common.loading}</p>
      ) : (
        <DataTable
          columns={cols}
          rows={rows}
          searchKeys={["caller_msisdn_masked", "call_sid", "department"]}
          searchPlaceholder={c.calls.search}
          emptyLabel={c.calls.none}
          pageSize={12}
        />
      )}

      <CallDetailDialog callId={selectedId} open={!!selectedId} onClose={() => setSelectedId(null)} />
    </div>
  );
}
