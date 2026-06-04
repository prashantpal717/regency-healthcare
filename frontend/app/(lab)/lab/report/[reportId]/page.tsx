"use client";

/**
 * NABL-format laboratory report (L3-D) — a print-optimised released report.
 *
 * Renders the validated report as a clean, single-column document: lab
 * header, patient + accession + dates, results table (with reference
 * ranges, flags, method), the interpretation, and the authenticating
 * pathologist's sign-out. A Print button (hidden on print) triggers the
 * browser print dialog with the page already laid out for paper.
 */

import { useQuery } from "@tanstack/react-query";
import { Printer, FlaskConical } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { labApi } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";
import { flagVariant } from "@/lib/lab/labStatus";

interface PageProps {
  params: { reportId: string };
}

function refText(low: number | null, high: number | null): string {
  if (low !== null && high !== null) return `${low} – ${high}`;
  if (low !== null) return `≥ ${low}`;
  if (high !== null) return `≤ ${high}`;
  return "—";
}

export default function LabReportPage({ params }: PageProps) {
  const { reportId } = params;
  const { t } = useI18n();
  const rp = t.lab.report;

  const report = useQuery({
    queryKey: ["lab", "report", reportId],
    queryFn: () => labApi.validationDetail(reportId),
  });

  const flagLabel = (f: string) => (t.lab.flags as Record<string, string>)[f] ?? f;
  const d = report.data;

  if (report.isLoading) return <Skeleton className="h-96 w-full max-w-3xl" />;
  if (report.isError || !d) return <p className="text-sm text-destructive">{t.lab.common.error}</p>;

  return (
    <div className="max-w-3xl mx-auto">
      <div className="flex justify-end mb-3 print:hidden">
        <Button variant="outline" size="sm" onClick={() => window.print()}>
          <Printer className="h-4 w-4 mr-1.5" aria-hidden />
          {rp.print}
        </Button>
      </div>

      <div className="bg-white text-slate-900 border rounded-lg p-8 print:border-0 print:p-0">
        {/* Lab header */}
        <div className="flex items-center gap-3 border-b border-slate-300 pb-4">
          <FlaskConical className="h-8 w-8 text-teal-700" aria-hidden />
          <div>
            <p className="text-lg font-bold">{d.hospital_name ?? "Regency Healthcare"}</p>
            <p className="text-xs text-slate-500">{rp.accredited}</p>
          </div>
          <p className="ml-auto text-sm font-semibold uppercase tracking-wide text-slate-600">
            {rp.title}
          </p>
        </div>

        {/* Patient + accession */}
        <div className="grid grid-cols-2 gap-x-8 gap-y-1 text-sm mt-4">
          <div><span className="text-slate-500">{rp.patient}: </span><span className="font-medium">{d.patient_name ?? "—"}</span></div>
          <div><span className="text-slate-500">{rp.accession}: </span><span className="font-mono">{d.accession_number ?? "—"}</span></div>
          <div><span className="text-slate-500">{rp.reportDate}: </span><span>{formatDate(d.report_date)}</span></div>
          <div><span className="text-slate-500">Panel: </span><span className="font-medium">{d.panel_name}</span></div>
        </div>

        {/* Results */}
        <table className="w-full text-sm mt-6 border-collapse">
          <thead>
            <tr className="border-y border-slate-300 text-left text-xs text-slate-500">
              <th className="py-2 pr-3 font-medium">{rp.test}</th>
              <th className="py-2 pr-3 font-medium">{rp.result}</th>
              <th className="py-2 pr-3 font-medium">{rp.unit}</th>
              <th className="py-2 pr-3 font-medium">{rp.reference}</th>
              <th className="py-2 font-medium">{rp.flag}</th>
            </tr>
          </thead>
          <tbody>
            {d.items.map((it) => (
              <tr key={it.id} className="border-b border-slate-100">
                <td className="py-2 pr-3 font-medium">
                  {it.test_name_en}
                  {it.method && <span className="block text-[10px] text-slate-400">{rp.method}: {it.method}</span>}
                </td>
                <td className="py-2 pr-3 tabular-nums font-semibold">{it.value}</td>
                <td className="py-2 pr-3 text-slate-500">{it.unit}</td>
                <td className="py-2 pr-3 text-slate-500 tabular-nums">
                  {refText(it.reference_min, it.reference_max)}
                </td>
                <td className="py-2">
                  {it.status !== "normal" && (
                    <Badge variant={flagVariant(it.status)}>{flagLabel(it.status)}</Badge>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {/* Interpretation */}
        {d.summary_en && (
          <div className="mt-6">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{rp.interpretation}</p>
            <p className="text-sm mt-1 whitespace-pre-line">{d.summary_en}</p>
          </div>
        )}

        {/* Sign-out */}
        <div className="mt-8 pt-4 border-t border-slate-300 text-sm">
          <p>
            <span className="text-slate-500">{rp.authenticatedBy}: </span>
            <span className="font-medium">{d.validated_by_name ?? "—"}</span>
            {d.validated_at && <span className="text-slate-500"> · {formatDate(d.validated_at)}</span>}
          </p>
          <p className="text-xs text-slate-400 mt-1">{rp.footer}</p>
        </div>
      </div>
    </div>
  );
}
