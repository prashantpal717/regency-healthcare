"use client";

/**
 * ESS — My Training — /employee/training (HR programme Phase 2).
 *
 * Read-only view of the signed-in employee's training records: nominations and
 * completed courses with renewal dates. Nomination + completion happen on the
 * HR admin surface (/hr/training); this is the employee-facing mirror.
 */

import { useQuery } from "@tanstack/react-query";
import { GraduationCap, CheckCircle2, Clock, AlertTriangle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { trainingApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

export default function MyTrainingPage() {
  const { t } = useI18n();
  const c = t.training;
  const mine = useQuery({ queryKey: ["employee", "training"], queryFn: () => trainingApi.myTraining() });

  return (
    <div className="max-w-2xl">
      <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
      <h1 className="text-2xl font-bold tracking-tight">{c.myTitle}</h1>
      <p className="text-sm text-muted-foreground mt-1 mb-5">{c.mySubtitle}</p>

      {mine.isLoading ? <Skeleton className="h-48 w-full rounded-xl" />
        : !mine.data?.length ? (
          <Card><CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <GraduationCap className="h-8 w-8" aria-hidden /><p className="text-sm">{c.noMine}</p>
          </CardContent></Card>
        ) : (
          <div className="space-y-2">
            {mine.data.map((r) => (
              <Card key={r.id}><CardContent className="flex items-center justify-between p-4">
                <div className="min-w-0">
                  <p className="font-medium text-sm flex items-center gap-2">
                    {r.course_title}
                    {r.is_mandatory && <Badge variant="secondary" className="text-[10px]">{c.mandatory}</Badge>}
                  </p>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    {(c.status as Record<string, string>)[r.status] ?? r.status}
                    {r.completed_on ? ` · ${c.completedOn} ${r.completed_on}` : ""}
                    {r.expires_on ? ` · ${c.expicon} ${r.expires_on}` : ""}
                  </p>
                </div>
                {r.status === "completed" && r.expired ? (
                  <Badge className="bg-amber-100 text-amber-700 hover:bg-amber-100"><AlertTriangle className="h-3.5 w-3.5 mr-1" aria-hidden />{c.expired}</Badge>
                ) : r.status === "completed" ? (
                  <Badge className="bg-emerald-100 text-emerald-700 hover:bg-emerald-100"><CheckCircle2 className="h-3.5 w-3.5 mr-1" aria-hidden />{c.current}</Badge>
                ) : (
                  <Badge variant="secondary"><Clock className="h-3.5 w-3.5 mr-1" aria-hidden />{c.status.nominated}</Badge>
                )}
              </CardContent></Card>
            ))}
          </div>
        )}
    </div>
  );
}
