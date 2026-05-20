"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  labReportsApi,
  type LabReportListItem,
  type LabReportDetail,
  type LabResultItem,
} from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  TestTube2,
  AlertTriangle,
  TrendingUp,
  TrendingDown,
  Minus,
  ChevronRight,
  ArrowLeft,
  FileText,
  Calendar,
  User,
  Building2,
} from "lucide-react";
import { useState } from "react";

function formatDate(d: string) {
  return new Date(d).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function statusBadge(status: string) {
  const map: Record<string, { variant: "default" | "secondary" | "destructive" | "outline"; label: string }> = {
    processing: { variant: "secondary", label: "Processing" },
    results_entered: { variant: "outline", label: "Results Entered" },
    released: { variant: "default", label: "Released" },
    viewed: { variant: "default", label: "Viewed" },
  };
  const s = map[status] ?? { variant: "secondary" as const, label: status };
  return <Badge variant={s.variant}>{s.label}</Badge>;
}

function resultStatusColor(status: string) {
  switch (status) {
    case "normal": return "text-green-600";
    case "low": return "text-amber-600";
    case "high": return "text-amber-600";
    case "critical": return "text-red-600 font-bold";
    default: return "text-muted-foreground";
  }
}

function ResultIcon({ status }: { status: string }) {
  switch (status) {
    case "high": return <TrendingUp className="h-4 w-4 text-amber-500" />;
    case "low": return <TrendingDown className="h-4 w-4 text-amber-500" />;
    case "critical": return <AlertTriangle className="h-4 w-4 text-red-500" />;
    default: return <Minus className="h-4 w-4 text-green-500" />;
  }
}

export default function ReportsPage() {
  useRequireAuth();
  const { t } = useI18n();
  const patientId = useAppStore((s) => s.patientId);
  const [selectedReport, setSelectedReport] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const { data: reports, isLoading } = useQuery({
    queryKey: ["lab-reports", patientId],
    queryFn: () => labReportsApi.list(patientId!),
    enabled: !!patientId,
  });

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["lab-report-detail", selectedReport],
    queryFn: () => labReportsApi.detail(selectedReport!),
    enabled: !!selectedReport,
  });

  const markViewed = useMutation({
    mutationFn: (id: string) => labReportsApi.markViewed(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["lab-reports"] });
    },
  });

  if (selectedReport && detail) {
    return (
      <div className="space-y-6">
        <Button
          variant="ghost"
          onClick={() => setSelectedReport(null)}
          className="gap-2"
        >
          <ArrowLeft className="h-4 w-4" /> Back to Reports
        </Button>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-xl">{detail.panel_name}</CardTitle>
                <p className="text-sm text-muted-foreground mt-1">
                  <Calendar className="inline h-3.5 w-3.5 mr-1" />
                  {formatDate(detail.report_date)}
                  {detail.ordered_by_name && (
                    <span className="ml-3">
                      <User className="inline h-3.5 w-3.5 mr-1" />
                      {detail.ordered_by_name}
                    </span>
                  )}
                  {detail.hospital_name && (
                    <span className="ml-3">
                      <Building2 className="inline h-3.5 w-3.5 mr-1" />
                      {detail.hospital_name}
                    </span>
                  )}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {detail.has_critical && (
                  <Badge variant="destructive" className="gap-1">
                    <AlertTriangle className="h-3 w-3" /> Critical Values
                  </Badge>
                )}
                {statusBadge(detail.status)}
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-6">
            {detail.summary && (
              <Card className="bg-blue-50 border-blue-200">
                <CardContent className="pt-4">
                  <div className="flex items-start gap-2">
                    <FileText className="h-5 w-5 text-blue-600 mt-0.5" />
                    <div>
                      <p className="font-medium text-blue-900 mb-1">AI Summary</p>
                      <p className="text-sm text-blue-800">
                        {detail.summary.summary_en}
                      </p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            )}

            <div className="border rounded-lg overflow-hidden">
              <table className="w-full text-sm">
                <thead className="bg-muted">
                  <tr>
                    <th className="px-4 py-3 text-left font-medium">Test</th>
                    <th className="px-4 py-3 text-right font-medium">Result</th>
                    <th className="px-4 py-3 text-right font-medium">Reference</th>
                    <th className="px-4 py-3 text-center font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {detail.result_items.map((item: LabResultItem) => (
                    <tr key={item.id} className={item.status === "critical" ? "bg-red-50" : ""}>
                      <td className="px-4 py-3">
                        <div className="font-medium">{item.test_name_en}</div>
                        {item.loinc_code && (
                          <div className="text-xs text-muted-foreground">
                            LOINC: {item.loinc_code}
                          </div>
                        )}
                      </td>
                      <td className={`px-4 py-3 text-right font-mono ${resultStatusColor(item.status)}`}>
                        {item.value} {item.unit}
                      </td>
                      <td className="px-4 py-3 text-right text-muted-foreground">
                        {item.reference_min != null && item.reference_max != null
                          ? `${item.reference_min} - ${item.reference_max} ${item.unit}`
                          : "—"}
                      </td>
                      <td className="px-4 py-3 text-center">
                        <div className="flex items-center justify-center gap-1">
                          <ResultIcon status={item.status} />
                          <span className={`text-xs capitalize ${resultStatusColor(item.status)}`}>
                            {item.status}
                          </span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="text-[11px] font-semibold tracking-[0.15em] uppercase text-blue-600/80 mb-1">
          PATIENT PORTAL
        </p>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">Lab Reports</h1>
        <p className="text-sm text-muted-foreground mt-1">View your lab test results and AI summaries</p>
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-24 rounded-lg" />
          ))}
        </div>
      ) : !reports?.length ? (
        <Card>
          <CardContent className="py-12 text-center">
            <TestTube2 className="h-12 w-12 mx-auto text-muted-foreground/50 mb-3" />
            <p className="text-muted-foreground">No lab reports available yet</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {reports.map((report: LabReportListItem) => (
            <Card
              key={report.id}
              className="cursor-pointer hover:shadow-md transition-shadow"
              onClick={() => {
                setSelectedReport(report.id);
                if (report.status === "released") {
                  markViewed.mutate(report.id);
                }
              }}
            >
              <CardContent className="py-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="rounded-full bg-blue-100 p-2.5">
                      <TestTube2 className="h-5 w-5 text-blue-600" />
                    </div>
                    <div>
                      <h3 className="font-semibold">{report.panel_name}</h3>
                      <div className="flex items-center gap-3 text-sm text-muted-foreground mt-0.5">
                        <span>{formatDate(report.report_date)}</span>
                        {report.ordered_by_name && (
                          <span>Dr. {report.ordered_by_name}</span>
                        )}
                        {report.hospital_name && (
                          <span>{report.hospital_name}</span>
                        )}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    {report.has_critical && (
                      <Badge variant="destructive" className="gap-1">
                        <AlertTriangle className="h-3 w-3" /> Critical
                      </Badge>
                    )}
                    {statusBadge(report.status)}
                    <ChevronRight className="h-5 w-5 text-muted-foreground" />
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
