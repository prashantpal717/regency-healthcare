"use client";

import { CalendarRange, FileText } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import type { CanvasVisit } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

const TYPE_VARIANT: Record<CanvasVisit["encounter_type"], "secondary" | "outline" | "destructive"> = {
  OPD: "secondary",
  IPD: "outline",
  EMERGENCY: "destructive",
};

interface VisitHistoryProps {
  visits: CanvasVisit[];
}

export function VisitHistory({ visits }: VisitHistoryProps) {
  const { t } = useI18n();
  const sorted = [...visits].sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime());

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <span className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
            <CalendarRange className="h-3.5 w-3.5 text-primary" aria-hidden />
          </span>
          {t.doctor.canvas.history.title}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {sorted.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t.doctor.canvas.history.empty}</p>
        ) : (
          <ol className="relative border-l border-border/60 ml-2 space-y-4 pl-5">
            {sorted.map((v) => (
              <li key={v.id} className="relative">
                <span
                  className={cn(
                    "absolute -left-[1.55rem] mt-1.5 h-2 w-2 rounded-full",
                    v.encounter_type === "EMERGENCY" ? "bg-rose-500" :
                    v.encounter_type === "IPD"       ? "bg-amber-500" : "bg-emerald-500"
                  )}
                  aria-hidden
                />
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <Badge variant={TYPE_VARIANT[v.encounter_type]} className="text-[10px]">
                    {v.encounter_type}
                  </Badge>
                  <span className="text-xs text-muted-foreground tabular-nums">
                    {formatDate(v.date)}
                  </span>
                  <span className="text-xs text-muted-foreground">· {v.doctor}</span>
                </div>
                <p className="text-sm font-medium">{v.chief_complaint}</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Dx: {v.diagnosis}
                </p>
                <p className="text-[11px] text-muted-foreground mt-1 inline-flex items-center gap-1">
                  <FileText className="h-3 w-3" aria-hidden />
                  {t.doctor.canvas.history.notesCount.replace("{n}", String(v.notes_count))}
                </p>
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}
