"use client";

/**
 * ResultChart — conditional visualisation for analytics result sets.
 *
 * Detects the shape of each output-filtered result set from the backend and
 * renders the right form (dataviz method: the data's job picks the form):
 *   - 1 row × 1 numeric column      → stat tile (a headline number is not a chart)
 *   - N rows × label + numeric col  → horizontal bar list (magnitude comparison)
 *   - anything else                 → compact table (the always-readable fallback)
 *
 * Colour rules: every chart here is a SINGLE series, so bars use the one brand
 * hue (`bg-primary`) — no categorical palette, no legend (the metric title
 * names the series). Values and labels always render in text tokens, never in
 * the series colour. Bars are thin, rounded at the data end, anchored to the
 * left baseline, and every row shows its exact value as text — so the "table
 * view" requirement is satisfied by construction.
 */

import type { AnalyticsResultSet } from "@/lib/api";

const MAX_BAR_ROWS = 8;

function isNumber(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

function numericColumns(rs: AnalyticsResultSet): string[] {
  return rs.columns.filter((c) => rs.rows.length > 0 && rs.rows.every((r) => isNumber(r[c])));
}

function formatValue(v: number): string {
  // Indian digit grouping for leadership-facing figures (1,65,000 style).
  return v.toLocaleString("en-IN", { maximumFractionDigits: 1 });
}

function metricTitle(rs: AnalyticsResultSet, isHindi: boolean): string {
  const label = isHindi ? rs.metric_label_hi : rs.metric_label_en;
  return label ?? (isHindi ? rs.label_hi : rs.label_en);
}

function StatTile({ rs, isHindi }: { rs: AnalyticsResultSet; isHindi: boolean }) {
  const col = rs.columns[0];
  const value = rs.rows[0]?.[col];
  return (
    <div className="rounded-lg border bg-background/60 px-4 py-3">
      <p className="text-[11px] font-medium text-muted-foreground">{metricTitle(rs, isHindi)}</p>
      <p className="text-2xl font-bold tracking-tight">
        {isNumber(value) ? formatValue(value) : String(value ?? "—")}
        {rs.unit && rs.unit !== "amount" && (
          <span className="ml-1 text-sm font-medium text-muted-foreground">{rs.unit}</span>
        )}
      </p>
    </div>
  );
}

function BarList({ rs, isHindi }: { rs: AnalyticsResultSet; isHindi: boolean }) {
  const numeric = numericColumns(rs);
  const valueCol = numeric[0];
  const labelCols = rs.columns.filter((c) => !numeric.includes(c));
  const rows = rs.rows.slice(0, MAX_BAR_ROWS);
  const max = Math.max(...rows.map((r) => (isNumber(r[valueCol]) ? (r[valueCol] as number) : 0)), 1);

  return (
    <div className="rounded-lg border bg-background/60 px-4 py-3">
      <p className="mb-2 text-[11px] font-medium text-muted-foreground">
        {metricTitle(rs, isHindi)}
      </p>
      <div className="space-y-1.5">
        {rows.map((row, i) => {
          const value = isNumber(row[valueCol]) ? (row[valueCol] as number) : 0;
          const label = labelCols.map((c) => String(row[c] ?? "")).filter(Boolean).join(" · ");
          return (
            <div key={i} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-2">
              <span className="truncate text-xs" title={label}>{label}</span>
              {/* Thin mark, rounded data end, anchored to the left baseline. */}
              <div className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: `${Math.max((value / max) * 100, 2)}%` }}
                />
              </div>
              <span className="text-xs font-medium tabular-nums">{formatValue(value)}</span>
            </div>
          );
        })}
      </div>
      {rs.rows.length > MAX_BAR_ROWS && (
        <p className="mt-1.5 text-[10px] text-muted-foreground">
          +{rs.rows.length - MAX_BAR_ROWS}
        </p>
      )}
    </div>
  );
}

function CompactTable({ rs, isHindi }: { rs: AnalyticsResultSet; isHindi: boolean }) {
  const rows = rs.rows.slice(0, MAX_BAR_ROWS);
  return (
    <div className="rounded-lg border bg-background/60 px-4 py-3">
      <p className="mb-2 text-[11px] font-medium text-muted-foreground">
        {metricTitle(rs, isHindi)}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-muted-foreground">
              {rs.columns.map((c) => (
                <th key={c} className="pb-1 pr-3 font-medium">{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="border-t">
                {rs.columns.map((c) => (
                  <td key={c} className="py-1 pr-3">
                    {isNumber(row[c]) ? formatValue(row[c] as number) : String(row[c] ?? "")}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ResultChart({
  results,
  isHindi,
}: {
  results: AnalyticsResultSet[];
  isHindi: boolean;
}) {
  if (!results.length) return null;
  return (
    <div className="grid gap-2 pt-1">
      {results.map((rs, i) => {
        if (!rs.rows.length) return null;
        const numeric = numericColumns(rs);
        const labelCols = rs.columns.filter((c) => !numeric.includes(c));
        if (rs.rows.length === 1 && numeric.length === 1 && labelCols.length === 0) {
          return <StatTile key={i} rs={rs} isHindi={isHindi} />;
        }
        if (rs.rows.length >= 1 && numeric.length >= 1 && labelCols.length >= 1) {
          return <BarList key={i} rs={rs} isHindi={isHindi} />;
        }
        return <CompactTable key={i} rs={rs} isHindi={isHindi} />;
      })}
    </div>
  );
}
