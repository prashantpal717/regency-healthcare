"use client";

/**
 * Pathologist sign-out queue (L1-D).
 *
 * Polls `GET /lab/validations` every 5 s and lists reports awaiting
 * validation, critical ones first, each linking into the sign-out canvas.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ClipboardCheck, AlertTriangle, ChevronRight } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { labApi } from "@/lib/api";
import { formatDate } from "@/lib/utils/format";

export default function LabValidationsPage() {
  const { t } = useI18n();
  const v = t.lab.validation;

  const pending = useQuery({
    queryKey: ["lab", "validations"],
    queryFn: () => labApi.validations(),
    refetchInterval: 5000,
  });

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{v.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{v.subtitle}</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ClipboardCheck className="h-4 w-4 text-teal-600" aria-hidden />
            {v.queue}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {pending.isLoading ? (
            <div className="space-y-2">
              {[0, 1].map((i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : !pending.data || pending.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{v.noPending}</p>
          ) : (
            <div className="space-y-2">
              {pending.data.map((r) => (
                <Link
                  key={r.report_id}
                  href={`/lab/validate/${r.report_id}`}
                  className="flex items-center gap-3 rounded-md border px-3 py-2.5 hover:border-teal-500/40 hover:bg-accent/40 transition-colors"
                >
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-foreground truncate">
                      {r.panel_name}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {r.patient_name ?? "—"}
                      {r.accession_number && ` · ${r.accession_number}`}
                      {` · ${formatDate(r.report_date)}`}
                    </p>
                  </div>
                  {r.has_critical && (
                    <Badge variant="destructive" className="gap-1">
                      <AlertTriangle className="h-3 w-3" aria-hidden />
                      {v.critical}
                    </Badge>
                  )}
                  <ChevronRight className="h-4 w-4 text-muted-foreground shrink-0" aria-hidden />
                </Link>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
