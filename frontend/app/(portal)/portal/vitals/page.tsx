"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, Heart, Wind, Droplets, Weight, Clock, TrendingUp, TrendingDown, Minus } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { portalApi } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { VitalsTrendChart } from "@/components/patient/VitalsTrendChart";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { formatDateTime } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

type VitalRecord = Awaited<ReturnType<typeof portalApi.vitals>>[number];

interface VitalConfig {
  label: (t: ReturnType<typeof useI18n>["t"]) => string;
  icon: React.ElementType;
  color: string;
  bg: string;
  render: (v: VitalRecord) => string;
  getValue: (v: VitalRecord) => number | null;
}

const VITAL_CONFIGS: VitalConfig[] = [
  {
    label: (t) => t.portal.bloodPressure,
    icon: Activity,
    color: "text-blue-600",
    bg: "bg-blue-500/10",
    render: (v) => v.bp_systolic && v.bp_diastolic ? `${v.bp_systolic}/${v.bp_diastolic}` : "—",
    getValue: (v) => v.bp_systolic ?? null,
  },
  {
    label: (t) => t.portal.heartRate,
    icon: Heart,
    color: "text-red-500",
    bg: "bg-red-500/10",
    render: (v) => v.heart_rate ? `${v.heart_rate} bpm` : "—",
    getValue: (v) => v.heart_rate ?? null,
  },
  {
    label: (t) => t.portal.spo2,
    icon: Wind,
    color: "text-sky-500",
    bg: "bg-sky-500/10",
    render: (v) => v.spo2 ? `${v.spo2}%` : "—",
    getValue: (v) => v.spo2 ?? null,
  },
  {
    label: (t) => t.portal.bloodSugar,
    icon: Droplets,
    color: "text-amber-500",
    bg: "bg-amber-500/10",
    render: (v) => v.blood_sugar ? `${v.blood_sugar} mg/dL` : "—",
    getValue: (v) => v.blood_sugar ?? null,
  },
  {
    label: (t) => t.portal.weight,
    icon: Weight,
    color: "text-purple-500",
    bg: "bg-purple-500/10",
    render: (v) => v.weight_kg ? `${v.weight_kg} kg` : "—",
    getValue: (v) => v.weight_kg ?? null,
  },
];

function TrendIcon({ current, previous }: { current: number | null; previous: number | null }) {
  if (current == null || previous == null) return <Minus className="h-3 w-3 text-muted-foreground" aria-hidden />;
  if (current > previous) return <TrendingUp className="h-3 w-3 text-amber-500" aria-label="trending up" />;
  if (current < previous) return <TrendingDown className="h-3 w-3 text-blue-500" aria-label="trending down" />;
  return <Minus className="h-3 w-3 text-green-500" aria-label="stable" />;
}

export default function VitalsPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  // Scope the cache by active caregiver context so a switch to a dependent
  // (or back to self) lands in a fresh cache slot and refetches with the
  // correct ``X-Acting-For`` header — instead of replaying the previous
  // profile's data for a beat.
  const acting = useAppStore((s) => s.activeDependentId);

  const { data = [], isLoading } = useQuery({
    queryKey: ["portal", "vitals", acting ?? "self"],
    queryFn: portalApi.vitals,
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  return (
    <div className="space-y-6">
      <PortalPageHero
        title={t.portal.vitals}
        subtitle={t.portal.vitalsSubtitle}
      />

      {isLoading ? (
        <div className="space-y-4">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-44 rounded-xl" />)}
        </div>
      ) : data.length === 0 ? (
        <Card>
          <CardContent className="py-16 text-center">
            <Activity className="h-12 w-12 mx-auto text-muted-foreground/40 mb-3" aria-hidden />
            <p className="text-muted-foreground">{t.portal.noRecords}</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          {/* Trend charts — 4 sparklines (BP, HR, sugar, SpO2) */}
          <VitalsTrendChart vitals={data} />

          {/* History list */}
          {data.map((record, idx) => {
            const prevRecord = data[idx + 1] ?? null;
            return (
              <Card
                key={record.id}
                className={cn(
                  "transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-blue-500/5",
                  idx === 0 && "ring-1 ring-blue-500/20",
                  "animate-in fade-in slide-in-from-bottom-3 duration-500",
                )}
                style={{ animationDelay: `${60 * idx}ms` }}
              >
                <CardHeader className="pb-3">
                  <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                    <Clock className="h-3.5 w-3.5" aria-hidden />
                    {formatDateTime(record.recorded_at)}
                    {idx === 0 && (
                      <span className="ml-auto text-[10px] font-semibold tracking-wider uppercase text-blue-600 bg-blue-500/10 px-2 py-0.5 rounded-full">
                        Latest
                      </span>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
                    {VITAL_CONFIGS.map((cfg) => {
                      const current = cfg.getValue(record);
                      const previous = prevRecord ? cfg.getValue(prevRecord) : null;
                      return (
                        <div
                          key={cfg.label(t)}
                          className="flex flex-col items-center gap-1.5 p-3 rounded-xl bg-muted/40 hover:bg-muted/60 transition-colors"
                        >
                          <div className={cn("h-9 w-9 rounded-full flex items-center justify-center", cfg.bg)}>
                            <cfg.icon className={cn("h-4 w-4", cfg.color)} aria-hidden />
                          </div>
                          <p className="text-[10px] text-muted-foreground text-center leading-tight">{cfg.label(t)}</p>
                          <p className="font-semibold text-sm">{cfg.render(record)}</p>
                          {idx === 0 && (
                            <div className="flex items-center gap-1">
                              <TrendIcon current={current} previous={previous} />
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
