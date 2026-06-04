"use client";

/**
 * Quality Control (L3-A) — control materials, run entry, Levey-Jennings.
 *
 * Left: the control materials with their latest Westgard status. Right:
 * for the selected control, a record-run form and a self-contained
 * Levey-Jennings SVG chart (mean + ±1/2/3 SD bands, points coloured by
 * Westgard outcome).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, FlaskConical } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError, type LabLeveyJennings } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { LabBadgeVariant } from "@/lib/lab/labStatus";

function qcVariant(status: string | null): LabBadgeVariant {
  switch (status) {
    case "pass": return "success";
    case "warning": return "warning";
    case "fail": return "destructive";
    default: return "secondary";
  }
}

const POINT_COLOR: Record<string, string> = {
  pass: "#0d9488",
  warning: "#d97706",
  fail: "#e11d48",
};

function LjChart({ chart }: { chart: LabLeveyJennings }) {
  const W = 600, H = 240, padL = 44, padR = 12, padT = 12, padB = 26;
  const { target_mean: mean, target_sd: sd, points } = chart;
  const yMin = mean - 4 * sd;
  const yMax = mean + 4 * sd;
  const y = (v: number) => padT + ((yMax - v) / (yMax - yMin)) * (H - padT - padB);
  const n = points.length;
  const x = (i: number) =>
    n <= 1 ? (padL + (W - padR)) / 2 : padL + (i / (n - 1)) * (W - padL - padR);

  const bands = [
    { k: 0, label: "x̄", dash: false, color: "#0d9488" },
    { k: 1, label: "+1s", dash: true, color: "#94a3b8" },
    { k: -1, label: "-1s", dash: true, color: "#94a3b8" },
    { k: 2, label: "+2s", dash: true, color: "#d97706" },
    { k: -2, label: "-2s", dash: true, color: "#d97706" },
    { k: 3, label: "+3s", dash: true, color: "#e11d48" },
    { k: -3, label: "-3s", dash: true, color: "#e11d48" },
  ];

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Levey-Jennings chart">
      {bands.map((b) => {
        const yy = y(mean + b.k * sd);
        return (
          <g key={b.k}>
            <line
              x1={padL} x2={W - padR} y1={yy} y2={yy}
              stroke={b.color} strokeWidth={b.k === 0 ? 1.5 : 1}
              strokeDasharray={b.dash ? "4 3" : undefined}
            />
            <text x={4} y={yy + 3} fontSize={9} fill={b.color}>{b.label}</text>
          </g>
        );
      })}
      {/* connecting line */}
      {n > 1 && (
        <polyline
          fill="none" stroke="#0f766e" strokeWidth={1}
          points={points.map((p, i) => `${x(i)},${y(p.value)}`).join(" ")}
        />
      )}
      {points.map((p, i) => (
        <circle
          key={i} cx={x(i)} cy={y(p.value)} r={4}
          fill={POINT_COLOR[p.status] ?? "#64748b"}
          stroke="white" strokeWidth={1}
        >
          <title>{`${p.value} (z=${p.z_score})${p.westgard_flags.length ? " · " + p.westgard_flags.join(", ") : ""}`}</title>
        </circle>
      ))}
    </svg>
  );
}

export default function LabQcPage() {
  const { t } = useI18n();
  const m = t.lab.qc;
  const qc = useQueryClient();

  const [selected, setSelected] = useState<string | null>(null);
  const [value, setValue] = useState("");

  const materials = useQuery({
    queryKey: ["lab", "qc", "materials"],
    queryFn: () => labApi.qcMaterials(),
    refetchInterval: 15000,
  });

  const chart = useQuery({
    queryKey: ["lab", "qc", "chart", selected],
    queryFn: () => labApi.qcChart(selected!),
    enabled: !!selected,
  });

  const record = useMutation({
    mutationFn: () =>
      labApi.qcRecordRun({ material_id: selected!, measured_value: Number(value) }),
    onSuccess: (r) => {
      toast({ title: m.saved, description: `${m.zscore} ${r.z_score} · ${r.status}${r.westgard_flags.length ? " (" + r.westgard_flags.join(", ") + ")" : ""}` });
      setValue("");
      qc.invalidateQueries({ queryKey: ["lab", "qc", "materials"] });
      qc.invalidateQueries({ queryKey: ["lab", "qc", "chart", selected] });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const selectedMaterial = materials.data?.find((x) => x.id === selected) ?? null;

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[20rem_1fr]">
        {/* Materials list */}
        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FlaskConical className="h-4 w-4 text-teal-600" aria-hidden />
              {m.materials}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5">
            {materials.isLoading ? (
              [0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)
            ) : (
              materials.data?.map((mat) => (
                <button
                  key={mat.id}
                  type="button"
                  onClick={() => setSelected(mat.id)}
                  className={cn(
                    "w-full text-left rounded-md border px-3 py-2 transition-colors",
                    selected === mat.id ? "border-teal-500/50 bg-teal-500/5" : "hover:bg-accent/40",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-foreground truncate">
                      {mat.test_name} · {mat.level}
                    </span>
                    <Badge variant={qcVariant(mat.latest_status)}>
                      {mat.latest_status ?? "—"}
                    </Badge>
                  </div>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {m.target}: {mat.target_mean} ± {mat.target_sd} {mat.unit ?? ""}
                  </p>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        {/* Chart + record */}
        <div className="space-y-4">
          {!selected ? (
            <Card><CardContent className="py-12 text-center text-sm text-muted-foreground">{m.selectMaterial}</CardContent></Card>
          ) : (
            <>
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Activity className="h-4 w-4 text-teal-600" aria-hidden />
                    {m.chart} — {selectedMaterial?.test_name} · {selectedMaterial?.level}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {chart.isLoading ? (
                    <Skeleton className="h-48 w-full" />
                  ) : chart.data && chart.data.points.length > 0 ? (
                    <LjChart chart={chart.data} />
                  ) : (
                    <p className="text-sm text-muted-foreground py-8 text-center">{m.noRuns}</p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">{m.record}</CardTitle>
                </CardHeader>
                <CardContent className="flex items-end gap-3">
                  <div className="flex-1 max-w-xs">
                    <label className="text-xs font-medium text-muted-foreground">
                      {m.value} {selectedMaterial?.unit ? `(${selectedMaterial.unit})` : ""}
                    </label>
                    <Input
                      type="number" inputMode="decimal" step="any"
                      value={value} onChange={(e) => setValue(e.target.value)}
                      className="mt-1"
                    />
                  </div>
                  <Button
                    onClick={() => record.mutate()}
                    disabled={value.trim() === "" || Number.isNaN(Number(value)) || record.isPending}
                    className="bg-teal-600 hover:bg-teal-700 text-white"
                  >
                    {m.submit}
                  </Button>
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
