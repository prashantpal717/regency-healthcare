"use client";

/**
 * Result entry — capture analyte values for an accessioned order item (L1-D).
 *
 * Loads the range-resolved analytes (`GET .../result-form`), lets the tech
 * type each value, and submits `POST .../results`. The backend flags each
 * value and creates a report awaiting pathologist sign-out, so on success
 * we route to the validation queue.
 */

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Beaker } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError } from "@/lib/api";

interface PageProps {
  params: { itemId: string };
}

function refText(low: number | null, high: number | null): string {
  if (low !== null && high !== null) return `${low} – ${high}`;
  if (low !== null) return `≥ ${low}`;
  if (high !== null) return `≤ ${high}`;
  return "—";
}

export default function LabResultEntryPage({ params }: PageProps) {
  const { itemId } = params;
  const { t } = useI18n();
  const m = t.lab.resultEntry;
  const router = useRouter();

  const [values, setValues] = useState<Record<string, string>>({});

  const form = useQuery({
    queryKey: ["lab", "result-form", itemId],
    queryFn: () => labApi.resultForm(itemId),
  });

  const submit = useMutation({
    mutationFn: () => {
      const results = Object.entries(values)
        .filter(([, v]) => v.trim() !== "" && !Number.isNaN(Number(v)))
        .map(([test_id, v]) => ({ test_id, value: Number(v) }));
      return labApi.enterResults(itemId, { results });
    },
    onSuccess: () => {
      toast({ title: m.saved });
      router.push("/lab/validations");
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const d = form.data;
  const filledCount = Object.values(values).filter((v) => v.trim() !== "" && !Number.isNaN(Number(v))).length;

  return (
    <div className="space-y-6 max-w-2xl">
      <Button asChild variant="ghost" size="sm" className="text-muted-foreground -ml-2">
        <Link href="/lab">
          <ArrowLeft className="h-4 w-4 mr-1.5" aria-hidden />
          {t.lab.collection.backToWorklist}
        </Link>
      </Button>

      {form.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : form.isError || !d ? (
        <p className="text-sm text-destructive">{t.lab.common.error}</p>
      ) : (
        <>
          <div>
            <h1 className="text-2xl font-bold text-foreground">{d.test_name_en}</h1>
            <p className="text-sm text-muted-foreground mt-1">
              {m.patient}: {d.patient_name ?? "—"}
              {d.patient_age !== null && ` · ${d.patient_age}y`}
              {` · ${d.patient_sex}`}
            </p>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Beaker className="h-4 w-4 text-teal-600" aria-hidden />
                {m.title}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground border-b">
                      <th className="py-2 pr-3 font-medium">{m.analyte}</th>
                      <th className="py-2 pr-3 font-medium">{m.reference}</th>
                      <th className="py-2 pr-3 font-medium">{m.unit}</th>
                      <th className="py-2 font-medium w-32">{m.value}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.analytes.map((a) => (
                      <tr key={a.test_id} className="border-b last:border-0">
                        <td className="py-2 pr-3 font-medium text-foreground">{a.name_en}</td>
                        <td className="py-2 pr-3 text-xs text-muted-foreground tabular-nums">
                          {refText(a.ref_low, a.ref_high)}
                        </td>
                        <td className="py-2 pr-3 text-xs text-muted-foreground">{a.unit ?? "—"}</td>
                        <td className="py-2">
                          <Input
                            type="number"
                            inputMode="decimal"
                            step="any"
                            value={values[a.test_id] ?? ""}
                            onChange={(e) =>
                              setValues((prev) => ({ ...prev, [a.test_id]: e.target.value }))
                            }
                            className="h-9"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-4 flex justify-end">
                <Button
                  onClick={() => submit.mutate()}
                  disabled={filledCount === 0 || submit.isPending}
                  className="bg-teal-600 hover:bg-teal-700 text-white"
                >
                  {m.submit}
                </Button>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
