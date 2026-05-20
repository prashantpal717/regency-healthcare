"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  HeartPulse, Users, AlertTriangle, CheckCircle, Clock,
  Loader2, Activity, Thermometer, ClipboardCheck, ArrowUpDown,
  BedDouble,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { nurseApi, type NurseWardPatient, type NurseTask } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
import { cn } from "@/lib/utils";

const REFETCH_MS = 30_000;

type Tab = "ward" | "tasks" | "vitals";

function relativeTime(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  const min = Math.round(ms / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr}h ago`;
  return `${Math.round(hr / 24)}d ago`;
}

function timeUntil(iso: string): string {
  const ms = new Date(iso).getTime() - Date.now();
  if (ms < 0) return "overdue";
  const min = Math.round(ms / 60000);
  if (min < 60) return `in ${min}m`;
  const hr = Math.round(min / 60);
  return `in ${hr}h`;
}

function PriorityBadge({ priority }: { priority: NurseTask["priority"] }) {
  const { t } = useI18n();
  const map: Record<NurseTask["priority"], { label: string; variant: "destructive" | "warning" | "default" }> = {
    high:   { label: t.nurse.taskPriority.high,   variant: "destructive" },
    medium: { label: t.nurse.taskPriority.medium,  variant: "warning" },
    low:    { label: t.nurse.taskPriority.low,     variant: "default" },
  };
  const { label, variant } = map[priority];
  return <Badge variant={variant} className="text-[10px]">{label}</Badge>;
}

function TaskStatusBadge({ status }: { status: NurseTask["status"] }) {
  const { t } = useI18n();
  const map: Record<NurseTask["status"], { label: string; cls: string }> = {
    pending:     { label: t.nurse.taskStatus.pending,     cls: "bg-amber-100 text-amber-800" },
    in_progress: { label: t.nurse.taskStatus.in_progress, cls: "bg-blue-100 text-blue-800" },
    completed:   { label: t.nurse.taskStatus.completed,   cls: "bg-green-100 text-green-800" },
  };
  const { label, cls } = map[status];
  return <span className={cn("text-[10px] font-medium px-2 py-0.5 rounded-full", cls)}>{label}</span>;
}

function MetricCard({ icon: Icon, label, value, alert }: {
  icon: typeof Users;
  label: string;
  value: number;
  alert?: boolean;
}) {
  return (
    <Card className={cn(alert && value > 0 && "ring-1 ring-amber-400")}>
      <CardContent className="p-4 flex items-center gap-3">
        <div className={cn(
          "h-10 w-10 rounded-xl flex items-center justify-center",
          alert && value > 0 ? "bg-amber-100" : "bg-primary/10"
        )}>
          <Icon className={cn("h-5 w-5", alert && value > 0 ? "text-amber-600" : "text-primary")} aria-hidden />
        </div>
        <div>
          <p className="text-2xl font-bold tabular-nums">{value}</p>
          <p className="text-[11px] text-muted-foreground">{label}</p>
        </div>
      </CardContent>
    </Card>
  );
}

function WardTable({ patients }: { patients: NurseWardPatient[] }) {
  const { t } = useI18n();
  const [expandedId, setExpandedId] = useState<string | null>(null);

  if (patients.length === 0) {
    return <p className="text-sm text-muted-foreground py-8 text-center">{t.nurse.noPatients}</p>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-[11px] text-muted-foreground">
            <th className="text-left py-2 px-2 font-medium">{t.nurse.bed}</th>
            <th className="text-left py-2 px-2 font-medium">{t.nurse.patient}</th>
            <th className="text-left py-2 px-2 font-medium hidden sm:table-cell">{t.nurse.ward}</th>
            <th className="text-left py-2 px-2 font-medium hidden md:table-cell">{t.nurse.diagnosis}</th>
            <th className="text-left py-2 px-2 font-medium hidden lg:table-cell">{t.nurse.doctor}</th>
            <th className="text-left py-2 px-2 font-medium">{t.nurse.lastVitals}</th>
          </tr>
        </thead>
        <tbody>
          {patients.map((p) => (
            <tr
              key={p.id}
              className={cn(
                "border-b hover:bg-muted/30 cursor-pointer transition-colors",
                p.vitals_overdue && "bg-amber-50/50"
              )}
              onClick={() => setExpandedId(expandedId === p.id ? null : p.id)}
            >
              <td className="py-2.5 px-2 font-mono text-xs">{p.bed}</td>
              <td className="py-2.5 px-2">
                <p className="font-medium">{p.patient_name}</p>
                <p className="text-[11px] text-muted-foreground">{p.age}y {p.gender}</p>
              </td>
              <td className="py-2.5 px-2 text-muted-foreground hidden sm:table-cell">{p.ward}</td>
              <td className="py-2.5 px-2 text-muted-foreground hidden md:table-cell max-w-[180px] truncate">{p.diagnosis}</td>
              <td className="py-2.5 px-2 text-muted-foreground hidden lg:table-cell">{p.doctor_name}</td>
              <td className="py-2.5 px-2">
                {p.last_vitals ? (
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2 text-xs">
                      <span className="font-medium">{p.last_vitals.bp}</span>
                      <span className="text-muted-foreground">HR {p.last_vitals.hr}</span>
                      <span className="text-muted-foreground">SpO₂ {p.last_vitals.spo2}%</span>
                    </div>
                    <p className={cn(
                      "text-[10px]",
                      p.vitals_overdue ? "text-amber-600 font-medium" : "text-muted-foreground"
                    )}>
                      {p.vitals_overdue && "⚠ "}
                      {p.last_vitals.recorded_at ? relativeTime(p.last_vitals.recorded_at) : "—"}
                    </p>
                  </div>
                ) : (
                  <span className="text-[11px] text-amber-600 font-medium">⚠ Not recorded</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TaskList({ tasks }: { tasks: NurseTask[] }) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const completeTask = useMutation({
    mutationFn: (id: string) => nurseApi.updateTask(id, "completed"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["nurse", "dashboard"] }),
  });

  const activeTasks = tasks.filter((tk) => tk.status !== "completed");
  const doneTasks = tasks.filter((tk) => tk.status === "completed");

  if (tasks.length === 0) {
    return <p className="text-sm text-muted-foreground py-8 text-center">{t.nurse.noTasks}</p>;
  }

  return (
    <div className="space-y-2">
      {activeTasks.map((tk) => (
        <div
          key={tk.id}
          className={cn(
            "flex items-start gap-3 p-3 rounded-lg border",
            tk.priority === "high" && "border-red-200 bg-red-50/30"
          )}
        >
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-1">
              <PriorityBadge priority={tk.priority} />
              <TaskStatusBadge status={tk.status} />
              <span className="text-[10px] text-muted-foreground ml-auto">
                {timeUntil(tk.due_at)}
              </span>
            </div>
            <p className="text-sm font-medium">{tk.description}</p>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              {tk.patient_name} · {tk.bed}
            </p>
          </div>
          {tk.status !== "completed" && (
            <Button
              size="sm"
              variant="outline"
              className="shrink-0 text-xs"
              disabled={completeTask.isPending}
              onClick={() => completeTask.mutate(tk.id)}
            >
              {completeTask.isPending && completeTask.variables === tk.id ? (
                <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
              ) : (
                <CheckCircle className="h-3 w-3 mr-1" aria-hidden />
              )}
              Done
            </Button>
          )}
        </div>
      ))}
      {doneTasks.length > 0 && (
        <div className="pt-3 border-t mt-3">
          <p className="text-[11px] font-medium text-muted-foreground mb-2">
            {t.nurse.taskStatus.completed} ({doneTasks.length})
          </p>
          {doneTasks.map((tk) => (
            <div key={tk.id} className="flex items-center gap-2 p-2 rounded opacity-60">
              <CheckCircle className="h-3.5 w-3.5 text-green-600 shrink-0" aria-hidden />
              <p className="text-xs text-muted-foreground line-through flex-1">{tk.description}</p>
              <span className="text-[10px] text-muted-foreground">{tk.patient_name}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function NursePortalInner() {
  const { t, isHindi } = useI18n();
  const [tab, setTab] = useState<Tab>("ward");

  const { data, isLoading } = useQuery({
    queryKey: ["nurse", "dashboard"],
    queryFn: () => nurseApi.dashboard(),
    refetchInterval: REFETCH_MS,
  });

  const tabs: { key: Tab; label: string; icon: typeof Users }[] = [
    { key: "ward",   label: t.nurse.tabs.ward,   icon: BedDouble },
    { key: "tasks",  label: t.nurse.tabs.tasks,  icon: ClipboardCheck },
    { key: "vitals", label: t.nurse.tabs.vitals, icon: Activity },
  ];

  return (
    <div>
      <PortalHeader portal="nurse" />

      <div className="mb-6">
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-2">
          {t.nurse.eyebrow}
        </p>
        <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {t.nurse.title}
        </h1>
        <p className={cn("text-sm text-muted-foreground mt-1.5", isHindi && "font-hindi")}>
          {t.nurse.subtitle}
        </p>
      </div>

      {/* Metric cards */}
      {isLoading ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20 rounded-xl" />
          ))}
        </div>
      ) : data ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
          <MetricCard icon={Users} label={t.nurse.metrics.patientsAssigned} value={data.patients_assigned} />
          <MetricCard icon={AlertTriangle} label={t.nurse.metrics.vitalsOverdue} value={data.vitals_overdue} alert />
          <MetricCard icon={Clock} label={t.nurse.metrics.tasksPending} value={data.tasks_pending} alert />
          <MetricCard icon={ArrowUpDown} label={t.nurse.metrics.dischargesReady} value={data.discharges_ready} />
        </div>
      ) : null}

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b mb-4">
        {tabs.map(({ key, label, icon: TIcon }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cn(
              "flex items-center gap-1.5 px-3 py-2 text-sm font-medium transition-colors border-b-2 -mb-px",
              tab === key
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            )}
          >
            <TIcon className="h-3.5 w-3.5" aria-hidden />
            {label}
          </button>
        ))}
      </div>

      {/* Tab content */}
      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-14 rounded-lg" />
          ))}
        </div>
      ) : data ? (
        <>
          {tab === "ward" && (
            <Card>
              <CardContent className="p-0 sm:p-2">
                <WardTable patients={data.ward_patients} />
              </CardContent>
            </Card>
          )}

          {tab === "tasks" && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <ClipboardCheck className="h-4 w-4 text-primary" aria-hidden />
                  {t.nurse.tasks}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <TaskList tasks={data.tasks} />
              </CardContent>
            </Card>
          )}

          {tab === "vitals" && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <Activity className="h-4 w-4 text-primary" aria-hidden />
                  {t.nurse.lastVitals}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-3">
                  {data.ward_patients
                    .filter((p) => p.last_vitals)
                    .sort((a, b) => {
                      const aTime = a.last_vitals?.recorded_at ?? "";
                      const bTime = b.last_vitals?.recorded_at ?? "";
                      return bTime.localeCompare(aTime);
                    })
                    .map((p) => (
                      <div key={p.id} className="flex items-center gap-3 p-3 rounded-lg border">
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium">{p.patient_name}</p>
                          <p className="text-[11px] text-muted-foreground">{p.bed} · {p.ward}</p>
                        </div>
                        <div className="flex items-center gap-3 text-xs">
                          <span title="BP" className="flex items-center gap-1">
                            <HeartPulse className="h-3 w-3 text-red-500" aria-hidden />
                            {p.last_vitals!.bp}
                          </span>
                          <span title="HR">HR {p.last_vitals!.hr}</span>
                          <span title="SpO₂">SpO₂ {p.last_vitals!.spo2}%</span>
                          <span title="Temp" className="hidden sm:inline">
                            <Thermometer className="h-3 w-3 inline mr-0.5" aria-hidden />
                            {p.last_vitals!.temp}°F
                          </span>
                        </div>
                        <span className={cn(
                          "text-[10px] shrink-0",
                          p.vitals_overdue ? "text-amber-600 font-medium" : "text-muted-foreground"
                        )}>
                          {p.last_vitals!.recorded_at ? relativeTime(p.last_vitals!.recorded_at) : "—"}
                        </span>
                      </div>
                    ))}
                </div>
              </CardContent>
            </Card>
          )}
        </>
      ) : null}
    </div>
  );
}

export default function NursePortalPage() {
  return (
    <AdminGuard allow={["nurse"]} portal="nurse">
      <NursePortalInner />
    </AdminGuard>
  );
}
