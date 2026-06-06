"use client";

/**
 * ESS My Attendance — /employee/attendance (HR programme S2).
 *
 * Read-only: a status-count summary strip + the signed-in employee's recent
 * attendance records. Graceful "not linked" handling via the 404 error state.
 */

import { useQuery } from "@tanstack/react-query";
import { CalendarClock, AlertTriangle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const STATUS_TONE: Record<string, string> = {
  present: "bg-emerald-500/10 text-emerald-700",
  late: "bg-amber-500/10 text-amber-700",
  absent: "bg-red-500/10 text-red-700",
  on_leave: "bg-blue-500/10 text-blue-700",
  week_off: "bg-muted text-muted-foreground",
  holiday: "bg-violet-500/10 text-violet-700",
  half_day: "bg-amber-500/10 text-amber-700",
};

export default function EmployeeAttendancePage() {
  const { t, isHindi } = useI18n();
  const a = t.attendance;
  const { data, isLoading, isError } = useQuery({
    queryKey: ["employee", "me", "attendance"],
    queryFn: () => employeeApi.myAttendance(),
    retry: false,
  });

  const cards: { key: keyof typeof a; value: number }[] = data
    ? [
        { key: "present", value: data.present },
        { key: "late", value: data.late },
        { key: "onLeave", value: data.on_leave },
        { key: "absent", value: data.absent },
        { key: "total", value: data.total },
      ]
    : [];

  return (
    <div className="max-w-4xl">
      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{a.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{a.subtitle}</p>
      </div>

      {isLoading && <Skeleton className="h-64 w-full rounded-xl" />}

      {isError && (
        <Card className="border-amber-500/20 bg-amber-500/5">
          <CardContent className="flex items-start gap-2.5 p-4 text-sm text-amber-900/80">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0 text-amber-600" aria-hidden />
            <span>{t.employee.profile.notLinked}</span>
          </CardContent>
        </Card>
      )}

      {data && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 mb-6">
            {cards.map((c) => (
              <Card key={c.key}>
                <CardContent className="p-4 text-center">
                  <p className="text-2xl font-bold">{c.value}</p>
                  <p className="text-[11px] text-muted-foreground mt-1">{a[c.key] as string}</p>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card className="overflow-hidden">
            {data.records.length === 0 ? (
              <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
                <CalendarClock className="h-8 w-8" aria-hidden />
                <p className="text-sm">{a.noRecords}</p>
              </CardContent>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">{a.date}</th>
                      <th className="px-4 py-2.5 font-medium">{a.status}</th>
                      <th className="px-4 py-2.5 font-medium hidden sm:table-cell">{a.source}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.records.map((r) => (
                      <tr key={r.id} className="border-t">
                        <td className="px-4 py-2.5">{r.date}</td>
                        <td className="px-4 py-2.5">
                          <Badge className={cn("font-medium", STATUS_TONE[r.status] ?? "")} variant="secondary">
                            {r.status}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5 hidden sm:table-cell text-muted-foreground">{r.source}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
