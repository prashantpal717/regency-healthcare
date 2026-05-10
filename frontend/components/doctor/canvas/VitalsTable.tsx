"use client";

import { ArrowDown, ArrowUp, Minus } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { CanvasVital } from "@/lib/api";
import { formatDateTime } from "@/lib/utils/format";

interface VitalsTableProps {
  vitals: CanvasVital[];
  /** Render at most this many rows (most recent first). */
  limit?: number;
}

function trend(curr: number | null, prev: number | null) {
  if (curr === null || prev === null) return null;
  if (curr > prev) return "up";
  if (curr < prev) return "down";
  return "same";
}

function TrendIcon({ direction }: { direction: ReturnType<typeof trend> }) {
  if (direction === "up")   return <ArrowUp   className="inline h-3 w-3 text-rose-500" aria-label="up" />;
  if (direction === "down") return <ArrowDown className="inline h-3 w-3 text-emerald-600" aria-label="down" />;
  if (direction === "same") return <Minus     className="inline h-3 w-3 text-muted-foreground" aria-label="unchanged" />;
  return null;
}

export function VitalsTable({ vitals, limit = 5 }: VitalsTableProps) {
  const { t } = useI18n();
  const rows = [...vitals]
    .sort((a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime())
    .slice(0, limit);

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">{t.doctor.canvas.vitals.title}</CardTitle>
      </CardHeader>
      <CardContent className="p-0">
        {rows.length === 0 ? (
          <p className="px-5 pb-5 text-sm text-muted-foreground">
            {t.doctor.canvas.vitals.empty}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-muted-foreground uppercase tracking-wider">
                <tr className="border-b">
                  <th className="text-left font-medium py-2 px-4">{t.doctor.canvas.vitals.recordedAt}</th>
                  <th className="text-right font-medium py-2 px-4">{t.doctor.canvas.vitals.bp}</th>
                  <th className="text-right font-medium py-2 px-4">{t.doctor.canvas.vitals.hr}</th>
                  <th className="text-right font-medium py-2 px-4">{t.doctor.canvas.vitals.spo2}</th>
                  <th className="text-right font-medium py-2 px-4 hidden sm:table-cell">{t.doctor.canvas.vitals.weight}</th>
                  <th className="text-right font-medium py-2 px-4 hidden md:table-cell">{t.doctor.canvas.vitals.temp}</th>
                  <th className="text-right font-medium py-2 px-4 hidden md:table-cell">{t.doctor.canvas.vitals.sugar}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((v, i) => {
                  const prev = rows[i + 1] ?? null;
                  return (
                    <tr key={v.id} className="border-b last:border-0 hover:bg-muted/40">
                      <td className="py-2.5 px-4 text-muted-foreground text-xs">
                        {formatDateTime(v.recorded_at)}
                      </td>
                      <td className="py-2.5 px-4 text-right tabular-nums">
                        {v.bp_systolic}/{v.bp_diastolic}{" "}
                        <TrendIcon direction={prev ? trend(v.bp_systolic, prev.bp_systolic) : null} />
                      </td>
                      <td className="py-2.5 px-4 text-right tabular-nums">
                        {v.heart_rate}{" "}
                        <TrendIcon direction={prev ? trend(v.heart_rate, prev.heart_rate) : null} />
                      </td>
                      <td className={cn(
                        "py-2.5 px-4 text-right tabular-nums",
                        v.spo2 < 95 && "text-rose-600 font-semibold"
                      )}>{v.spo2}%</td>
                      <td className="py-2.5 px-4 text-right tabular-nums hidden sm:table-cell">
                        {v.weight_kg !== null ? `${v.weight_kg} kg` : "—"}
                      </td>
                      <td className="py-2.5 px-4 text-right tabular-nums hidden md:table-cell">
                        {v.temp_c !== null ? `${v.temp_c}°C` : "—"}
                      </td>
                      <td className="py-2.5 px-4 text-right tabular-nums hidden md:table-cell">
                        {v.blood_sugar !== null ? `${v.blood_sugar}` : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
