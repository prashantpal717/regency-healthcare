"use client";

import { Pill, UtensilsCrossed } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import type { CanvasMedication } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";

interface MedicationsListProps {
  medications: CanvasMedication[];
}

export function MedicationsList({ medications }: MedicationsListProps) {
  const { t } = useI18n();

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <span className="h-7 w-7 rounded-lg bg-emerald-500/10 flex items-center justify-center">
            <Pill className="h-3.5 w-3.5 text-emerald-700" aria-hidden />
          </span>
          {t.doctor.canvas.medications.title}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {medications.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {t.doctor.canvas.medications.empty}
          </p>
        ) : (
          <ul className="space-y-2.5" role="list">
            {medications.map((m) => (
              <li
                key={m.id}
                className="flex items-start justify-between gap-3 rounded-lg border px-3 py-2.5 hover:bg-muted/40 transition-colors"
              >
                <div className="min-w-0">
                  <p className="font-medium text-sm">{m.name}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    {m.dose} · {m.frequency}
                  </p>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {t.doctor.canvas.medications.startedOn.replace("{date}", formatDate(m.start_date))}
                  </p>
                </div>
                {m.with_food && (
                  <Badge variant="outline" className="shrink-0 text-[10px] gap-1">
                    <UtensilsCrossed className="h-3 w-3" aria-hidden />
                    {t.doctor.canvas.medications.withFood}
                  </Badge>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
