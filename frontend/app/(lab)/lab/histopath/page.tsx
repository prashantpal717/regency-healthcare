"use client";

/**
 * Histopathology / cytology (L3-E) — narrative anatomic-pathology cases.
 *
 * Left: case list (with status) + a compact "new case" form. Right: the
 * selected case — read-only specimen/history and editable gross /
 * microscopic / diagnosis fields, with Save and Sign-out actions. Distinct
 * from the numeric result path; the sign-out requires a diagnosis and
 * notifies the patient (server-side).
 */

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Microscope, Plus } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError, type LabHistopathCase } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { LabBadgeVariant } from "@/lib/lab/labStatus";

function caseVariant(status: string): LabBadgeVariant {
  switch (status) {
    case "reported": return "success";
    case "microscopy": return "warning";
    case "grossing": return "secondary";
    default: return "outline";
  }
}

export default function LabHistopathPage() {
  const { t } = useI18n();
  const hp = t.lab.histopath;
  const qc = useQueryClient();

  const [selected, setSelected] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [newCase, setNewCase] = useState({ patient_id: "", specimen_type: "", clinical_history: "" });
  const [fields, setFields] = useState({ gross_description: "", microscopic_description: "", diagnosis: "" });

  const cases = useQuery({
    queryKey: ["lab", "histopath"],
    queryFn: () => labApi.histopath(),
    refetchInterval: 15000,
  });

  const detail = useQuery({
    queryKey: ["lab", "histopath", selected],
    queryFn: () => labApi.histopathGet(selected!),
    enabled: !!selected,
  });

  // Seed the editable fields when a case loads.
  useEffect(() => {
    if (detail.data) {
      setFields({
        gross_description: detail.data.gross_description ?? "",
        microscopic_description: detail.data.microscopic_description ?? "",
        diagnosis: detail.data.diagnosis ?? "",
      });
    }
  }, [detail.data?.id, detail.data]);

  const statusLabel = (s: string) =>
    s === "received" ? hp.statusReceived
    : s === "grossing" ? hp.statusGrossing
    : s === "microscopy" ? hp.statusMicroscopy
    : s === "reported" ? hp.statusReported
    : s;

  const create = useMutation({
    mutationFn: () =>
      labApi.histopathCreate({
        patient_id: newCase.patient_id.trim(),
        specimen_type: newCase.specimen_type.trim(),
        clinical_history: newCase.clinical_history || null,
      }),
    onSuccess: (c) => {
      toast({ title: hp.saved });
      setNewCase({ patient_id: "", specimen_type: "", clinical_history: "" });
      setAdding(false);
      setSelected(c.id);
      qc.invalidateQueries({ queryKey: ["lab", "histopath"] });
    },
    onError: (e: unknown) => toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const save = useMutation({
    mutationFn: () => labApi.histopathUpdate(selected!, fields),
    onSuccess: () => {
      toast({ title: hp.saved });
      qc.invalidateQueries({ queryKey: ["lab", "histopath"] });
      qc.invalidateQueries({ queryKey: ["lab", "histopath", selected] });
    },
    onError: (e: unknown) => toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const report = useMutation({
    mutationFn: async () => {
      await labApi.histopathUpdate(selected!, fields);
      return labApi.histopathReport(selected!);
    },
    onSuccess: () => {
      toast({ title: hp.reported });
      qc.invalidateQueries({ queryKey: ["lab", "histopath"] });
      qc.invalidateQueries({ queryKey: ["lab", "histopath", selected] });
    },
    onError: (e: unknown) => toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const d: LabHistopathCase | undefined = detail.data;
  const isReported = d?.status === "reported";

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-foreground">{hp.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{hp.subtitle}</p>
        </div>
        <Button variant="outline" size="sm" onClick={() => setAdding((a) => !a)}>
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />
          {hp.newCase}
        </Button>
      </div>

      {adding && (
        <Card>
          <CardContent className="py-4 grid gap-3 sm:grid-cols-3">
            <Input placeholder={hp.patientId} value={newCase.patient_id} onChange={(e) => setNewCase({ ...newCase, patient_id: e.target.value })} />
            <Input placeholder={hp.specimen} value={newCase.specimen_type} onChange={(e) => setNewCase({ ...newCase, specimen_type: e.target.value })} />
            <Input placeholder={hp.clinicalHistory} value={newCase.clinical_history} onChange={(e) => setNewCase({ ...newCase, clinical_history: e.target.value })} />
            <Button
              onClick={() => create.mutate()}
              disabled={!newCase.patient_id.trim() || !newCase.specimen_type.trim() || create.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white sm:col-span-3 sm:w-fit"
            >
              {hp.create}
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-[20rem_1fr]">
        {/* Case list */}
        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Microscope className="h-4 w-4 text-teal-600" aria-hidden />
              {hp.cases}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5">
            {cases.isLoading ? (
              [0, 1].map((i) => <Skeleton key={i} className="h-12 w-full" />)
            ) : !cases.data || cases.data.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">{hp.none}</p>
            ) : (
              cases.data.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelected(c.id)}
                  className={cn(
                    "w-full text-left rounded-md border px-3 py-2 transition-colors",
                    selected === c.id ? "border-teal-500/50 bg-teal-500/5" : "hover:bg-accent/40",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-foreground truncate">{c.specimen_type}</span>
                    <Badge variant={caseVariant(c.status)}>{statusLabel(c.status)}</Badge>
                  </div>
                  <p className="text-[11px] text-muted-foreground mt-0.5 font-mono">{c.accession_number}</p>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        {/* Editor */}
        {!selected ? (
          <Card><CardContent className="py-12 text-center text-sm text-muted-foreground">{hp.select}</CardContent></Card>
        ) : detail.isLoading || !d ? (
          <Skeleton className="h-96 w-full" />
        ) : (
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="text-base">{d.specimen_type}</CardTitle>
                <Badge variant={caseVariant(d.status)}>{statusLabel(d.status)}</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="text-sm">
                <span className="text-muted-foreground">{hp.patientId}: </span>{d.patient_name ?? "—"}
                {d.clinical_history && (
                  <p className="mt-1"><span className="text-muted-foreground">{hp.clinicalHistory}: </span>{d.clinical_history}</p>
                )}
              </div>

              {(["gross_description", "microscopic_description", "diagnosis"] as const).map((key) => (
                <div key={key}>
                  <label className="text-xs font-medium text-muted-foreground">
                    {key === "gross_description" ? hp.gross : key === "microscopic_description" ? hp.micro : hp.diagnosis}
                  </label>
                  <Textarea
                    value={fields[key]}
                    onChange={(e) => setFields({ ...fields, [key]: e.target.value })}
                    rows={key === "diagnosis" ? 2 : 3}
                    disabled={isReported}
                    className="mt-1 text-sm"
                  />
                </div>
              ))}

              {!isReported && (
                <div className="flex gap-2">
                  <Button variant="outline" onClick={() => save.mutate()} disabled={save.isPending}>
                    {hp.save}
                  </Button>
                  <Button
                    onClick={() => report.mutate()}
                    disabled={!fields.diagnosis.trim() || report.isPending}
                    className="bg-teal-600 hover:bg-teal-700 text-white"
                  >
                    {hp.report}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
