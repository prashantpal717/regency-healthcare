"use client";

/**
 * Pathologist sign-out canvas (L1-D) — the HITL gate.
 *
 * Shows the flagged results and the rule-based interpretation (editable
 * before sign-out). Accept releases the report (charge + patient
 * notification, server-side); reject discards the results for re-run.
 * The summary textarea is the human-in-the-loop edit surface — nothing
 * is auto-released.
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, AlertTriangle, ShieldCheck, Sparkles, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError } from "@/lib/api";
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

export default function LabValidatePage({ params }: PageProps) {
  const { reportId } = params;
  const { t } = useI18n();
  const v = t.lab.validation;
  const router = useRouter();

  const [summary, setSummary] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [aiAssisted, setAiAssisted] = useState(false);

  const report = useQuery({
    queryKey: ["lab", "validation", reportId],
    queryFn: () => labApi.validationDetail(reportId),
  });

  // Seed the editable summary once the report loads.
  useEffect(() => {
    if (report.data?.summary_en && summary === "") setSummary(report.data.summary_en);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [report.data?.summary_en]);

  const accept = useMutation({
    mutationFn: () =>
      labApi.validate(reportId, { action: "accept", summary_en: summary || null }),
    onSuccess: () => {
      toast({ title: v.released });
      router.push("/lab/validations");
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const interpret = useMutation({
    mutationFn: () => labApi.interpret(reportId),
    onSuccess: (draft) => {
      setSummary(draft.summary_en);
      setAiAssisted(draft.ai_enriched);
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const reject = useMutation({
    mutationFn: () => labApi.validate(reportId, { action: "reject", reason: reason || null }),
    onSuccess: () => {
      toast({ title: v.rejected });
      router.push("/lab/validations");
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const flagLabel = (f: string) => (t.lab.flags as Record<string, string>)[f] ?? f;
  const d = report.data;

  return (
    <div className="space-y-6 max-w-2xl">
      <Button asChild variant="ghost" size="sm" className="text-muted-foreground -ml-2">
        <Link href="/lab/validations">
          <ArrowLeft className="h-4 w-4 mr-1.5" aria-hidden />
          {v.queue}
        </Link>
      </Button>

      {report.isLoading ? (
        <Skeleton className="h-72 w-full" />
      ) : report.isError || !d ? (
        <p className="text-sm text-destructive">{t.lab.common.error}</p>
      ) : (
        <>
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-2xl font-bold text-foreground">{d.panel_name}</h1>
              <p className="text-sm text-muted-foreground mt-1">
                {d.patient_name ?? "—"}
                {d.accession_number && ` · ${d.accession_number}`}
              </p>
            </div>
            {d.has_critical && (
              <Badge variant="destructive" className="gap-1">
                <AlertTriangle className="h-3 w-3" aria-hidden />
                {v.critical}
              </Badge>
            )}
          </div>

          {/* Results */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{v.result}</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground border-b">
                      <th className="py-2 pr-3 font-medium">{t.lab.resultEntry.analyte}</th>
                      <th className="py-2 pr-3 font-medium">{v.result}</th>
                      <th className="py-2 pr-3 font-medium">{v.reference}</th>
                      <th className="py-2 font-medium">{v.flag}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.items.map((it) => (
                      <tr key={it.id} className="border-b last:border-0">
                        <td className="py-2 pr-3 font-medium text-foreground">{it.test_name_en}</td>
                        <td className="py-2 pr-3 tabular-nums">
                          {it.value} {it.unit}
                        </td>
                        <td className="py-2 pr-3 text-xs text-muted-foreground tabular-nums">
                          {refText(it.reference_min, it.reference_max)}
                        </td>
                        <td className="py-2">
                          <Badge variant={flagVariant(it.status)}>{flagLabel(it.status)}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          {/* Interpretation (HITL edit) */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="text-base flex items-center gap-2">
                  {v.summary}
                  {aiAssisted && (
                    <Badge variant="secondary" className="gap-1">
                      <Sparkles className="h-3 w-3" aria-hidden />
                      {v.aiAssisted}
                    </Badge>
                  )}
                </CardTitle>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => interpret.mutate()}
                  disabled={interpret.isPending}
                >
                  <Sparkles className="h-3.5 w-3.5 mr-1.5" aria-hidden />
                  {v.generateAi}
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              <Textarea
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                rows={5}
                className="text-sm"
              />
              {rejecting ? (
                <div className="space-y-2 rounded-md border border-destructive/30 bg-destructive/5 p-3">
                  <label className="text-xs font-medium text-muted-foreground">{v.rejectReason}</label>
                  <Input value={reason} onChange={(e) => setReason(e.target.value)} className="bg-background" />
                  <div className="flex gap-2">
                    <Button
                      variant="destructive"
                      size="sm"
                      onClick={() => reject.mutate()}
                      disabled={reject.isPending}
                    >
                      {v.reject}
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => setRejecting(false)}>
                      <X className="h-4 w-4 mr-1" aria-hidden />
                      {t.lab.common.cancel}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex gap-2">
                  <Button
                    onClick={() => accept.mutate()}
                    disabled={accept.isPending}
                    className="bg-teal-600 hover:bg-teal-700 text-white"
                  >
                    <ShieldCheck className="h-4 w-4 mr-1.5" aria-hidden />
                    {v.accept}
                  </Button>
                  <Button variant="outline" onClick={() => setRejecting(true)}>
                    {v.reject}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
