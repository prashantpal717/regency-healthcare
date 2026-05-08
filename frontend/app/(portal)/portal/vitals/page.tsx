"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, Heart, Wind, Droplets, Weight, Clock } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { portalApi } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime } from "@/lib/utils/format";

const VITAL_ROWS = [
  { label: (t: ReturnType<typeof useI18n>["t"]) => t.portal.bloodPressure, icon: Activity, color: "text-blue-600",
    render: (v: ReturnType<typeof portalApi.vitals> extends Promise<infer R> ? R[number] : never) =>
      v.bp_systolic && v.bp_diastolic ? `${v.bp_systolic}/${v.bp_diastolic} mmHg` : "—" },
  { label: (t: ReturnType<typeof useI18n>["t"]) => t.portal.heartRate, icon: Heart, color: "text-red-500",
    render: (v: any) => v.heart_rate ? `${v.heart_rate} bpm` : "—" },
  { label: (t: ReturnType<typeof useI18n>["t"]) => t.portal.spo2, icon: Wind, color: "text-sky-500",
    render: (v: any) => v.spo2 ? `${v.spo2}%` : "—" },
  { label: (t: ReturnType<typeof useI18n>["t"]) => t.portal.bloodSugar, icon: Droplets, color: "text-amber-500",
    render: (v: any) => v.blood_sugar ? `${v.blood_sugar} mg/dL` : "—" },
  { label: (t: ReturnType<typeof useI18n>["t"]) => t.portal.weight, icon: Weight, color: "text-purple-500",
    render: (v: any) => v.weight_kg ? `${v.weight_kg} kg` : "—" },
];

export default function VitalsPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();

  const { data = [], isLoading } = useQuery({
    queryKey: ["portal", "vitals"],
    queryFn: portalApi.vitals,
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">{t.portal.vitals}</h1>

      {isLoading ? (
        <div className="space-y-4">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-40 rounded-xl" />)}
        </div>
      ) : data.length === 0 ? (
        <p className="text-muted-foreground">{t.portal.noRecords}</p>
      ) : (
        <div className="space-y-4">
          {data.map((record) => (
            <Card key={record.id}>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                  <Clock className="h-3.5 w-3.5" aria-hidden />
                  {formatDateTime(record.recorded_at)}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
                  {VITAL_ROWS.map(({ label, icon: Icon, color, render }) => (
                    <div key={label(t)} className="text-center">
                      <Icon className={`h-5 w-5 mx-auto mb-1 ${color}`} aria-hidden />
                      <p className="text-xs text-muted-foreground">{label(t)}</p>
                      <p className="font-semibold text-sm mt-0.5">{render(record as any)}</p>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
