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
import { Input } from "@/components/ui/input";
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
  Search,
  X,
} from "lucide-react";
import { useState } from "react";

import { PortalEmptyState } from "@/components/patient/PortalEmptyState";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { LabTracker } from "@/components/patient/LabTracker";
import { cn } from "@/lib/utils";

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
  // Prefer dependent context when a caregiver has switched. The lab-reports
  // endpoint takes patient_id in the URL (no X-Acting-For support yet), so
  // the page must do the swap itself.
  const selfPatientId = useAppStore((s) => s.patientId);
  const acting        = useAppStore((s) => s.activeDependentId);
  const patientId     = acting ?? selfPatientId;
  const [selectedReport, setSelectedReport] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const queryClient = useQueryClient();

  const { data: reports, isLoading } = useQuery({
    queryKey: ["lab-reports", patientId],
    queryFn: () => labReportsApi.list(patientId!),
    enabled: !!patientId,
    // Poll so newly released lab results show up within 60 s.
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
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

  // Free-text filter — matches panel name, ordering doctor, hospital.
  const q = search.trim().toLowerCase();
  const filteredReports = (reports ?? []).filter((r) => {
    if (!q) return true;
    return (
      (r.panel_name ?? "").toLowerCase().includes(q) ||
      (r.ordered_by_name ?? "").toLowerCase().includes(q) ||
      (r.hospital_name ?? "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <PortalPageHero
        title="Lab Reports"
        subtitle="View your lab test results and AI summaries"
        live
      />

      {/* Live tracker — in-flight orders (collection → ready) */}
      <LabTracker />

      {/* Search input — only show once there's something to filter */}
      {reports && reports.length > 0 && (
        <div className="relative max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by panel, doctor, or hospital…"
            className="pl-9 h-9"
            aria-label="Search lab reports"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label="Clear search"
            >
              <X className="h-3.5 w-3.5" aria-hidden />
            </button>
          )}
        </div>
      )}

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-24 rounded-lg" />
          ))}
        </div>
      ) : !reports?.length ? (
        <PortalEmptyState
          icon={TestTube2}
          title={t.portal.empty.labReportsTitle}
          description={t.portal.empty.labReportsDesc}
          iconColor="text-purple-600"
        />
      ) : filteredReports.length === 0 ? (
        <p className="text-sm text-muted-foreground text-center py-12">
          No reports match "{search}".
        </p>
      ) : (
        <div className="space-y-3">
          {filteredReports.map((report: LabReportListItem, idx: number) => (
            <Card
              key={report.id}
              className={cn(
                "cursor-pointer transition-all duration-300",
                "hover:-translate-y-0.5 hover:shadow-lg hover:shadow-purple-500/5 hover:border-purple-500/30",
                report.has_critical && "ring-1 ring-red-500/30",
                "animate-in fade-in slide-in-from-bottom-3 duration-500",
              )}
              style={{ animationDelay: `${50 * idx}ms` }}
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
