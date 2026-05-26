"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, Download, TestTube, Scan, Stethoscope, ClipboardList } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { portalApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/utils/format";

const RECORD_ICONS: Record<string, React.ElementType> = {
  lab_report: TestTube,
  imaging: Scan,
  prescription: ClipboardList,
  discharge_summary: Stethoscope,
};

const RECORD_COLORS: Record<string, string> = {
  lab_report: "text-blue-600 bg-blue-50",
  imaging: "text-purple-600 bg-purple-50",
  prescription: "text-green-600 bg-green-50",
  discharge_summary: "text-orange-600 bg-orange-50",
};

export default function RecordsPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  // Cache slot per caregiver context — see vitals page for the rationale.
  const acting = useAppStore((s) => s.activeDependentId);

  const { data = [], isLoading } = useQuery({
    queryKey: ["portal", "records", acting ?? "self"],
    queryFn: portalApi.records,
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">{t.portal.records}</h1>

      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20 rounded-xl" />)}
        </div>
      ) : data.length === 0 ? (
        <p className="text-muted-foreground">{t.portal.noRecords}</p>
      ) : (
        <div className="space-y-3">
          {data.map((record) => {
            const Icon = RECORD_ICONS[record.record_type] ?? FileText;
            const colorClass = RECORD_COLORS[record.record_type] ?? "text-primary bg-primary/10";

            return (
              <Card key={record.id}>
                <CardContent className="p-4">
                  <div className="flex items-center gap-4">
                    <div className={`h-10 w-10 rounded-full flex items-center justify-center shrink-0 ${colorClass}`}>
                      <Icon className="h-5 w-5" aria-hidden />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <h3 className="font-medium text-sm truncate">{record.title}</h3>
                        <Badge variant="outline" className="text-xs shrink-0">
                          {record.record_type.replace("_", " ")}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {formatDate(record.recorded_at)}
                      </p>
                    </div>
                    {record.file_url && (
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8 shrink-0"
                        asChild
                      >
                        <a
                          href={record.file_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          aria-label={`Download ${record.title}`}
                        >
                          <Download className="h-4 w-4" aria-hidden />
                        </a>
                      </Button>
                    )}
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
