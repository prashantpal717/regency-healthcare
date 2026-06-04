"use client";

/**
 * Accessioning — receive a collected specimen by barcode (L1-D).
 *
 * Scan the tube → `POST /lab/specimens/accession` assigns the durable
 * accession number and advances the order to `received`. The most recent
 * result is shown so the tech can confirm the assignment.
 */

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ScanLine, CheckCircle2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError, type LabOrderDetail } from "@/lib/api";
import { orderStatusVariant } from "@/lib/lab/labStatus";

export default function LabAccessionPage() {
  const { t } = useI18n();
  const m = t.lab.accession;

  const [barcode, setBarcode] = useState("");
  const [last, setLast] = useState<LabOrderDetail | null>(null);

  const accession = useMutation({
    mutationFn: (code: string) => labApi.accession({ barcode: code.trim() }),
    onSuccess: (order) => {
      setLast(order);
      setBarcode("");
      toast({ title: m.received });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const statusLabel = (s: string) => (t.lab.status as Record<string, string>)[s] ?? s;
  const lastSpecimen = last?.specimens.find((s) => s.accession_number) ?? last?.specimens[0];

  return (
    <div className="space-y-6 max-w-xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ScanLine className="h-4 w-4 text-teal-600" aria-hidden />
            {m.barcode}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (barcode.trim()) accession.mutate(barcode);
            }}
            className="flex gap-2"
          >
            <Input
              value={barcode}
              onChange={(e) => setBarcode(e.target.value)}
              placeholder={m.barcodePlaceholder}
              className="font-mono"
              autoFocus
            />
            <Button
              type="submit"
              disabled={!barcode.trim() || accession.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white shrink-0"
            >
              {m.receive}
            </Button>
          </form>
        </CardContent>
      </Card>

      {last && lastSpecimen && (
        <Card className="border-teal-500/40">
          <CardContent className="py-4 space-y-2">
            <div className="flex items-center gap-2 text-teal-700">
              <CheckCircle2 className="h-5 w-5" aria-hidden />
              <span className="font-semibold">{last.patient_name ?? "—"}</span>
              <Badge variant={orderStatusVariant(last.status)} className="ml-auto">
                {statusLabel(last.status)}
              </Badge>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">{m.accessionNo}</span>
              <span className="font-mono font-semibold text-foreground">
                {lastSpecimen.accession_number ?? "—"}
              </span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">{m.barcode}</span>
              <span className="font-mono text-foreground">{lastSpecimen.barcode}</span>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
