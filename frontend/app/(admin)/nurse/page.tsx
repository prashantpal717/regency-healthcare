"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  HeartPulse, Users, AlertTriangle, CheckCircle, Clock,
  Loader2, Activity, Thermometer, ClipboardCheck, ArrowUpDown,
  BedDouble, Plus, Stethoscope, Droplet, Play, Sparkles, ClipboardList, Send,
  Pill, ShieldCheck, PauseCircle, XCircle, FileText, Siren, ArrowDownUp, Check,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  nurseApi,
  type NurseWardPatient,
  type NurseTask,
  type NurseHandover,
  type MARAdministration,
  type CarePlanItem,
  type ClinicalEscalation,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { toast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";

/**
 * NEWS2-inspired early-warning score (a colour cue, not a clinical-grade
 * calculation). Aggregates SpO₂, heart rate, systolic BP and temperature into
 * a coarse severity so the ward board can surface the sickest patients first.
 */
type RiskLevel = "stable" | "low" | "elevated" | "high";

function news2(v: NurseWardPatient["last_vitals"]): RiskLevel | null {
  if (!v) return null;
  let score = 0;
  if (v.spo2 != null) score += v.spo2 < 92 ? 3 : v.spo2 <= 93 ? 2 : v.spo2 <= 95 ? 1 : 0;
  if (v.hr != null) {
    score += v.hr <= 40 ? 3 : v.hr <= 50 ? 1 : v.hr <= 90 ? 0 : v.hr <= 110 ? 1 : v.hr <= 130 ? 2 : 3;
  }
  const sys = v.bp ? parseInt(v.bp.split("/")[0], 10) : NaN;
  if (!Number.isNaN(sys)) {
    score += sys <= 90 ? 3 : sys <= 100 ? 2 : sys <= 110 ? 1 : sys >= 220 ? 3 : 0;
  }
  if (v.temp != null) {
    score += v.temp < 95 ? 3 : v.temp <= 96.8 ? 1 : v.temp <= 100.4 ? 0 : v.temp <= 102.2 ? 1 : 2;
  }
  if (score >= 5) return "high";
  if (score >= 3) return "elevated";
  if (score >= 1) return "low";
  return "stable";
}

const RISK_STYLES: Record<RiskLevel, { ring: string; dot: string; text: string }> = {
  stable:   { ring: "ring-emerald-400/40", dot: "bg-emerald-500", text: "text-emerald-700" },
  low:      { ring: "ring-amber-400/50",   dot: "bg-amber-500",   text: "text-amber-700" },
  elevated: { ring: "ring-orange-400/60",  dot: "bg-orange-500",  text: "text-orange-700" },
  high:     { ring: "ring-rose-500/60",    dot: "bg-rose-500",    text: "text-rose-700" },
};

const REFETCH_MS = 30_000;

type Tab = "ward" | "tasks" | "vitals" | "meds" | "handover";

const TASK_TYPES = [
  "medication", "vitals", "hygiene", "mobility",
  "wound_care", "observation", "sample_collection", "other",
] as const;
const SHIFTS = ["morning", "evening", "night"] as const;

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

/** A single patient bed card on the ward board, colour-cued by NEWS2 risk. */
function BedCard({
  p,
  onRecord,
  onChart,
  onEscalate,
}: {
  p: NurseWardPatient;
  onRecord: (p: NurseWardPatient) => void;
  onChart: (p: NurseWardPatient) => void;
  onEscalate: (p: NurseWardPatient) => void;
}) {
  const { t } = useI18n();
  const risk = news2(p.last_vitals);
  const style = risk ? RISK_STYLES[risk] : null;

  return (
    <div
      className={cn(
        "rounded-xl border bg-background p-3.5 shadow-sm transition-shadow hover:shadow-md ring-1",
        style ? style.ring : "ring-transparent",
        p.vitals_overdue && "border-amber-300"
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <BedDouble className="h-3.5 w-3.5 text-muted-foreground shrink-0" aria-hidden />
            <span className="font-mono text-xs font-semibold">{p.bed}</span>
            {risk && (
              <span className="inline-flex items-center gap-1 ml-1">
                <span className={cn("h-1.5 w-1.5 rounded-full", style!.dot)} aria-hidden />
                <span className={cn("text-[10px] font-medium", style!.text)}>{t.nurse.risk[risk]}</span>
              </span>
            )}
          </div>
          <p className="mt-1.5 font-semibold text-sm truncate">{p.patient_name}</p>
          <p className="text-[11px] text-muted-foreground">{p.age}y {p.gender} · {p.doctor_name}</p>
          <p className="text-[11px] text-muted-foreground mt-0.5 truncate" title={p.diagnosis}>
            {p.diagnosis}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button
            size="sm" variant="outline" className="h-7 px-2 text-[11px]"
            onClick={() => onRecord(p)}
          >
            <Plus className="h-3 w-3 mr-1" aria-hidden />
            {t.nurse.recordVitals}
          </Button>
          <Button
            size="icon" variant="ghost" className="h-7 w-7"
            title={t.nurse.chart.title} onClick={() => onChart(p)}
          >
            <FileText className="h-3.5 w-3.5" aria-hidden />
          </Button>
          <Button
            size="icon" variant="ghost"
            className="h-7 w-7 text-rose-600 hover:text-rose-700 hover:bg-rose-50"
            title={t.nurse.escalate.action} onClick={() => onEscalate(p)}
          >
            <Siren className="h-3.5 w-3.5" aria-hidden />
          </Button>
        </div>
      </div>

      <div className="mt-2.5 pt-2.5 border-t flex items-center justify-between gap-2">
        {p.last_vitals ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px]">
            <span className="inline-flex items-center gap-1 font-medium">
              <HeartPulse className="h-3 w-3 text-rose-500" aria-hidden />{p.last_vitals.bp ?? "—"}
            </span>
            <span className="text-muted-foreground">HR {p.last_vitals.hr ?? "—"}</span>
            <span className="text-muted-foreground">SpO₂ {p.last_vitals.spo2 ?? "—"}%</span>
            {p.last_vitals.temp != null && (
              <span className="text-muted-foreground inline-flex items-center gap-0.5">
                <Thermometer className="h-3 w-3" aria-hidden />{p.last_vitals.temp}°F
              </span>
            )}
          </div>
        ) : (
          <span className="text-[11px] text-amber-600 font-medium">⚠ {t.nurse.board.noVitals}</span>
        )}
        <span
          className={cn(
            "text-[10px] shrink-0",
            p.vitals_overdue ? "text-amber-600 font-medium" : "text-muted-foreground"
          )}
        >
          {p.vitals_overdue && "⚠ "}
          {p.last_vitals?.recorded_at ? relativeTime(p.last_vitals.recorded_at) : t.nurse.board.overdue}
        </span>
      </div>
    </div>
  );
}

/** Ward board — patient bed cards grouped by ward. */
function WardBoard({
  patients,
  onRecord,
  onChart,
  onEscalate,
}: {
  patients: NurseWardPatient[];
  onRecord: (p: NurseWardPatient) => void;
  onChart: (p: NurseWardPatient) => void;
  onEscalate: (p: NurseWardPatient) => void;
}) {
  const { t } = useI18n();
  if (patients.length === 0) {
    return <p className="text-sm text-muted-foreground py-8 text-center">{t.nurse.noPatients}</p>;
  }

  // Group by ward, preserving first-seen order.
  const groups = new Map<string, NurseWardPatient[]>();
  for (const p of patients) {
    const list = groups.get(p.ward) ?? [];
    list.push(p);
    groups.set(p.ward, list);
  }

  return (
    <div className="space-y-6">
      {Array.from(groups.entries()).map(([ward, list]) => (
        <div key={ward}>
          <div className="flex items-center gap-2 mb-2.5">
            <Stethoscope className="h-4 w-4 text-primary" aria-hidden />
            <h3 className="text-sm font-semibold">{ward}</h3>
            <Badge variant="secondary" className="text-[10px]">
              {list.length} {t.nurse.board.occupied}
            </Badge>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {list.map((p) => (
              <BedCard
                key={p.id} p={p}
                onRecord={onRecord} onChart={onChart} onEscalate={onEscalate}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

/** Bedside vitals-entry modal — writes a nurse reading via `nurseApi`. */
function VitalsModal({
  patient,
  onClose,
}: {
  patient: NurseWardPatient | null;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const vf = t.nurse.vitalsForm;
  const [form, setForm] = useState({ bp: "", hr: "", spo2: "", temp: "", sugar: "", weight: "", notes: "" });
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: () => {
      const num = (s: string) => (s.trim() === "" ? null : Number(s));
      const payload: Record<string, unknown> = {
        bp: form.bp.trim() || null,
        hr: num(form.hr),
        spo2: num(form.spo2),
        temp: num(form.temp),
        sugar: num(form.sugar),
        weight: num(form.weight),
        notes: form.notes.trim() || null,
      };
      return nurseApi.recordVitals(patient!.id, payload);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "dashboard"] });
      toast({ title: vf.recorded });
      onClose();
    },
    onError: (e: unknown) => setError(e instanceof Error ? e.message : vf.atLeastOne),
  });

  const hasAny = Object.entries(form).some(([k, v]) => k !== "notes" && v.trim() !== "");

  const field = (key: keyof typeof form, label: string, placeholder: string) => (
    <div>
      <label className="text-[11px] font-medium text-muted-foreground">{label}</label>
      <Input
        value={form[key]}
        onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
        placeholder={placeholder}
        className="mt-1 h-9"
        inputMode={key === "bp" ? "text" : "decimal"}
      />
    </div>
  );

  return (
    <Dialog open={patient !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" aria-hidden />
            {vf.title}
            {patient && <span className="text-muted-foreground font-normal">· {patient.patient_name}</span>}
          </DialogTitle>
        </DialogHeader>

        <div className="grid grid-cols-2 gap-3">
          {field("bp", vf.bp, vf.bpPlaceholder)}
          {field("hr", vf.hr, vf.hrPlaceholder)}
          {field("spo2", vf.spo2, vf.spo2Placeholder)}
          {field("temp", vf.temp, vf.tempPlaceholder)}
          {field("sugar", vf.sugar, vf.sugarPlaceholder)}
          {field("weight", vf.weight, vf.weightPlaceholder)}
        </div>
        <div>
          <label className="text-[11px] font-medium text-muted-foreground">{vf.notes}</label>
          <Textarea
            value={form.notes}
            onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
            placeholder={vf.notesPlaceholder}
            className="mt-1 min-h-[60px]"
          />
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden />
            {error}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={save.isPending}>
            {vf.cancel}
          </Button>
          <Button onClick={() => { setError(null); save.mutate(); }} disabled={!hasAny || save.isPending}>
            {save.isPending ? (
              <><Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />{vf.saving}</>
            ) : (
              <><Droplet className="h-3.5 w-3.5 mr-1.5" aria-hidden />{vf.save}</>
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function TaskList({ tasks }: { tasks: NurseTask[] }) {
  const { t } = useI18n();
  const qc = useQueryClient();

  const move = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      nurseApi.updateTask(id, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["nurse", "dashboard"] }),
  });

  const activeTasks = tasks.filter((tk) => tk.status !== "completed");
  const doneTasks = tasks.filter((tk) => tk.status === "completed");

  if (tasks.length === 0) {
    return <p className="text-sm text-muted-foreground py-8 text-center">{t.nurse.noTasks}</p>;
  }

  const pendingFor = (id: string, status: string) =>
    move.isPending && move.variables?.id === id && move.variables?.status === status;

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
          <div className="flex shrink-0 items-center gap-1.5">
            {tk.status === "pending" && (
              <Button
                size="sm"
                variant="ghost"
                className="text-xs h-8 px-2"
                disabled={pendingFor(tk.id, "in_progress")}
                onClick={() => move.mutate({ id: tk.id, status: "in_progress" })}
              >
                {pendingFor(tk.id, "in_progress") ? (
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                ) : (
                  <Play className="h-3 w-3 mr-1" aria-hidden />
                )}
                {t.nurse.taskForm.start}
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              className="text-xs"
              disabled={pendingFor(tk.id, "completed")}
              onClick={() => move.mutate({ id: tk.id, status: "completed" })}
            >
              {pendingFor(tk.id, "completed") ? (
                <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
              ) : (
                <CheckCircle className="h-3 w-3 mr-1" aria-hidden />
              )}
              {t.nurse.taskStatus.completed}
            </Button>
          </div>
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

/** Create-task modal — picks an admitted patient and a task spec. */
function TaskModal({
  open,
  wardPatients,
  onClose,
}: {
  open: boolean;
  wardPatients: NurseWardPatient[];
  onClose: () => void;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const tf = t.nurse.taskForm;
  const [form, setForm] = useState({
    admission_id: "",
    description: "",
    task_type: "medication",
    priority: "medium",
    dueIn: "2",
  });

  const create = useMutation({
    mutationFn: () => {
      const hours = Number(form.dueIn) || 0;
      return nurseApi.createTask({
        admission_id: form.admission_id,
        description: form.description.trim(),
        task_type: form.task_type,
        priority: form.priority,
        due_at: new Date(Date.now() + hours * 3600000).toISOString(),
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "dashboard"] });
      toast({ title: tf.created });
      onClose();
    },
  });

  const valid = form.admission_id !== "" && form.description.trim() !== "";
  const selectCls =
    "mt-1 h-9 w-full rounded-md border bg-background px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30";

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ClipboardList className="h-4 w-4 text-primary" aria-hidden />
            {tf.title}
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-3">
          <div>
            <label className="text-[11px] font-medium text-muted-foreground">{tf.patient}</label>
            <select
              className={selectCls}
              value={form.admission_id}
              onChange={(e) => setForm((f) => ({ ...f, admission_id: e.target.value }))}
            >
              <option value="">{tf.selectPatient}</option>
              {wardPatients.map((p) => (
                <option key={p.id} value={p.id}>{p.bed} · {p.patient_name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-[11px] font-medium text-muted-foreground">{tf.description}</label>
            <Input
              value={form.description}
              onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              placeholder={tf.descriptionPlaceholder}
              className="mt-1 h-9"
            />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="text-[11px] font-medium text-muted-foreground">{tf.type}</label>
              <select
                className={selectCls}
                value={form.task_type}
                onChange={(e) => setForm((f) => ({ ...f, task_type: e.target.value }))}
              >
                {TASK_TYPES.map((ty) => (
                  <option key={ty} value={ty}>{t.nurse.taskType[ty]}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-[11px] font-medium text-muted-foreground">{tf.priority}</label>
              <select
                className={selectCls}
                value={form.priority}
                onChange={(e) => setForm((f) => ({ ...f, priority: e.target.value }))}
              >
                <option value="high">{t.nurse.taskPriority.high}</option>
                <option value="medium">{t.nurse.taskPriority.medium}</option>
                <option value="low">{t.nurse.taskPriority.low}</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] font-medium text-muted-foreground">{tf.dueIn}</label>
              <Input
                type="number"
                min={0}
                value={form.dueIn}
                onChange={(e) => setForm((f) => ({ ...f, dueIn: e.target.value }))}
                className="mt-1 h-9"
              />
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={create.isPending}>
            {t.nurse.vitalsForm.cancel}
          </Button>
          <Button onClick={() => create.mutate()} disabled={!valid || create.isPending}>
            {create.isPending ? (
              <><Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />{tf.creating}</>
            ) : (
              <><Plus className="h-3.5 w-3.5 mr-1.5" aria-hidden />{tf.create}</>
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const HANDOVER_STATUS_STYLE: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700",
  submitted: "bg-blue-100 text-blue-800",
  acknowledged: "bg-green-100 text-green-800",
};

/** Shift handover — SBAR form with an AI draft helper + recent-handover list. */
function HandoverPanel() {
  const { t, isHindi } = useI18n();
  const qc = useQueryClient();
  const h = t.nurse.handover;
  const [sbar, setSbar] = useState({
    shift: "morning",
    situation: "",
    background: "",
    assessment: "",
    recommendation: "",
  });
  const [aiAssisted, setAiAssisted] = useState(false);

  const { data: handovers } = useQuery({
    queryKey: ["nurse", "handovers"],
    queryFn: () => nurseApi.listHandovers(),
    refetchInterval: REFETCH_MS,
  });

  const draft = useMutation({
    mutationFn: () => nurseApi.aiDraftHandover({ shift: sbar.shift }),
    onSuccess: (d) => {
      setSbar((s) => ({
        ...s,
        situation: d.situation ?? "",
        background: d.background ?? "",
        assessment: d.assessment ?? "",
        recommendation: d.recommendation ?? "",
      }));
      setAiAssisted(true);
    },
  });

  const submit = useMutation({
    mutationFn: () =>
      nurseApi.createHandover({
        shift: sbar.shift,
        situation: sbar.situation.trim() || null,
        background: sbar.background.trim() || null,
        assessment: sbar.assessment.trim() || null,
        recommendation: sbar.recommendation.trim() || null,
        submit: true,
        ai_assisted: aiAssisted,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "handovers"] });
      toast({ title: h.submitted });
      setSbar({ shift: sbar.shift, situation: "", background: "", assessment: "", recommendation: "" });
      setAiAssisted(false);
    },
  });

  const ack = useMutation({
    mutationFn: (id: string) => nurseApi.handoverAction(id, "acknowledge"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["nurse", "handovers"] }),
  });

  const hasContent = [sbar.situation, sbar.background, sbar.assessment, sbar.recommendation].some(
    (v) => v.trim() !== ""
  );
  const field = (key: "situation" | "background" | "assessment" | "recommendation", label: string) => (
    <div>
      <label className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">{label}</label>
      <Textarea
        value={sbar[key]}
        onChange={(e) => setSbar((s) => ({ ...s, [key]: e.target.value }))}
        className="mt-1 min-h-[56px]"
      />
    </div>
  );

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="text-base flex items-center gap-2">
              <ClipboardList className="h-4 w-4 text-primary" aria-hidden />
              {h.title}
            </CardTitle>
            <div className="flex items-center gap-2">
              <select
                className="h-8 rounded-md border bg-background px-2 text-xs"
                value={sbar.shift}
                onChange={(e) => setSbar((s) => ({ ...s, shift: e.target.value }))}
                aria-label={h.shift}
              >
                {SHIFTS.map((sh) => (
                  <option key={sh} value={sh}>{t.nurse.shifts[sh]}</option>
                ))}
              </select>
              <Button
                size="sm"
                variant="outline"
                className="text-xs"
                disabled={draft.isPending}
                onClick={() => draft.mutate()}
              >
                {draft.isPending ? (
                  <Loader2 className="h-3 w-3 mr-1 animate-spin" aria-hidden />
                ) : (
                  <Sparkles className="h-3 w-3 mr-1" aria-hidden />
                )}
                {draft.isPending ? h.drafting : h.draftWithAI}
              </Button>
            </div>
          </div>
          <p className={cn("text-xs text-muted-foreground mt-1", isHindi && "font-hindi")}>{h.subtitle}</p>
        </CardHeader>
        <CardContent className="space-y-3">
          {aiAssisted && (
            <div className="flex items-center gap-2 rounded-md border border-violet-200 bg-violet-50 px-3 py-2 text-xs text-violet-700">
              <Sparkles className="h-3.5 w-3.5 shrink-0" aria-hidden />
              {h.aiHint}
            </div>
          )}
          {field("situation", h.situation)}
          {field("background", h.background)}
          {field("assessment", h.assessment)}
          {field("recommendation", h.recommendation)}
          <div className="flex justify-end">
            <Button
              disabled={!hasContent || submit.isPending}
              onClick={() => submit.mutate()}
            >
              {submit.isPending ? (
                <><Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />{h.submitting}</>
              ) : (
                <><Send className="h-3.5 w-3.5 mr-1.5" aria-hidden />{h.submit}</>
              )}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">{h.recent}</CardTitle>
        </CardHeader>
        <CardContent>
          {!handovers || handovers.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{h.noHandovers}</p>
          ) : (
            <div className="space-y-2">
              {handovers.map((ho: NurseHandover) => (
                <div key={ho.id} className="rounded-lg border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold capitalize">
                      {t.nurse.shifts[ho.shift as keyof typeof t.nurse.shifts] ?? ho.shift}
                    </span>
                    <span className={cn(
                      "text-[10px] font-medium px-2 py-0.5 rounded-full",
                      HANDOVER_STATUS_STYLE[ho.status] ?? "bg-muted"
                    )}>
                      {h.status[ho.status as keyof typeof h.status] ?? ho.status}
                    </span>
                  </div>
                  {ho.situation && (
                    <p className="text-[11px] text-muted-foreground mt-1.5 line-clamp-3">{ho.situation}</p>
                  )}
                  <div className="flex items-center justify-between mt-2">
                    {ho.ai_assisted && (
                      <span className="inline-flex items-center gap-1 text-[10px] text-violet-600">
                        <Sparkles className="h-3 w-3" aria-hidden /> AI
                      </span>
                    )}
                    {ho.status === "submitted" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-7 px-2 text-[11px] ml-auto"
                        disabled={ack.isPending}
                        onClick={() => ack.mutate(ho.id)}
                      >
                        <CheckCircle className="h-3 w-3 mr-1" aria-hidden />
                        {h.acknowledge}
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function clockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** Medication round — ward-wide due doses with a 5-rights administer gate. */
function MedsPanel() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const m = t.nurse.meds;
  const [confirmGive, setConfirmGive] = useState<MARAdministration | null>(null);
  const [reasonFor, setReasonFor] = useState<{ dose: MARAdministration; action: "held" | "missed" } | null>(null);
  const [reason, setReason] = useState("");

  const { data: due, isLoading } = useQuery({
    queryKey: ["nurse", "meds"],
    queryFn: () => nurseApi.dueMeds(),
    refetchInterval: REFETCH_MS,
  });

  const record = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      nurseApi.recordAdministration(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "meds"] });
      qc.invalidateQueries({ queryKey: ["nurse", "dashboard"] });
      toast({ title: m.recorded });
      setConfirmGive(null);
      setReasonFor(null);
      setReason("");
    },
  });

  if (isLoading) {
    return (
      <div className="space-y-2">
        {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16 rounded-lg" />)}
      </div>
    );
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Pill className="h-4 w-4 text-primary" aria-hidden />
          {m.title}
          {due && due.length > 0 && (
            <Badge variant="secondary" className="text-[10px]">{due.length} {m.due}</Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {!due || due.length === 0 ? (
          <p className="text-sm text-muted-foreground py-8 text-center">{m.noDue}</p>
        ) : (
          <div className="space-y-2">
            {due.map((d) => (
              <div
                key={d.id}
                className={cn(
                  "flex flex-wrap items-center gap-3 p-3 rounded-lg border",
                  d.overdue && "border-amber-300 bg-amber-50/40"
                )}
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold">{d.drug_name}</span>
                    <span className="text-xs text-muted-foreground">{d.dose}</span>
                    {d.route && <span className="text-[10px] text-muted-foreground uppercase">· {d.route}</span>}
                  </div>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {d.patient_name} · {d.bed}
                  </p>
                </div>
                <span className={cn(
                  "text-[11px] tabular-nums inline-flex items-center gap-1 shrink-0",
                  d.overdue ? "text-amber-700 font-medium" : "text-muted-foreground"
                )}>
                  <Clock className="h-3 w-3" aria-hidden />
                  {d.overdue && "⚠ "}{clockTime(d.scheduled_at)}
                </span>
                <div className="flex items-center gap-1.5 shrink-0">
                  <Button size="sm" className="h-8 px-2.5 text-xs" onClick={() => setConfirmGive(d)}>
                    <ShieldCheck className="h-3.5 w-3.5 mr-1" aria-hidden />
                    {m.administer}
                  </Button>
                  <Button
                    size="sm" variant="ghost" className="h-8 px-2 text-[11px]"
                    onClick={() => { setReason(""); setReasonFor({ dose: d, action: "held" }); }}
                  >
                    <PauseCircle className="h-3.5 w-3.5 mr-1" aria-hidden />{m.hold}
                  </Button>
                  <Button
                    size="sm" variant="ghost"
                    className="h-8 px-2 text-[11px] text-rose-600 hover:text-rose-700"
                    onClick={() => { setReason(""); setReasonFor({ dose: d, action: "missed" }); }}
                  >
                    <XCircle className="h-3.5 w-3.5 mr-1" aria-hidden />{m.miss}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>

      {/* 5-rights confirmation before administering */}
      <Dialog open={confirmGive !== null} onOpenChange={(o) => !o && setConfirmGive(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-600" aria-hidden />
              {m.fiveRights}
            </DialogTitle>
          </DialogHeader>
          {confirmGive && (
            <ul className="space-y-1.5 text-sm">
              <li className="flex justify-between gap-3"><span className="text-muted-foreground">{m.rightPatient}</span><span className="font-medium">{confirmGive.patient_name} · {confirmGive.bed}</span></li>
              <li className="flex justify-between gap-3"><span className="text-muted-foreground">{m.rightDrug}</span><span className="font-medium">{confirmGive.drug_name}</span></li>
              <li className="flex justify-between gap-3"><span className="text-muted-foreground">{m.rightDose}</span><span className="font-medium">{confirmGive.dose}</span></li>
              <li className="flex justify-between gap-3"><span className="text-muted-foreground">{m.rightRoute}</span><span className="font-medium">{confirmGive.route ?? "—"}</span></li>
              <li className="flex justify-between gap-3"><span className="text-muted-foreground">{m.rightTime}</span><span className="font-medium tabular-nums">{clockTime(confirmGive.scheduled_at)}</span></li>
            </ul>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmGive(null)} disabled={record.isPending}>
              {t.nurse.vitalsForm.cancel}
            </Button>
            <Button
              onClick={() => confirmGive && record.mutate({ id: confirmGive.id, body: { action: "given", route: confirmGive.route ?? "oral" } })}
              disabled={record.isPending}
            >
              {record.isPending ? (
                <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5 mr-1.5" aria-hidden />
              )}
              {m.confirmGive}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Reason required for hold / miss */}
      <Dialog open={reasonFor !== null} onOpenChange={(o) => !o && setReasonFor(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {reasonFor?.action === "held" ? m.hold : m.miss}
              {reasonFor && <span className="text-muted-foreground font-normal"> · {reasonFor.dose.drug_name}</span>}
            </DialogTitle>
          </DialogHeader>
          <div>
            <label className="text-[11px] font-medium text-muted-foreground">{m.reason}</label>
            <Textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={m.reasonPlaceholder}
              className="mt-1 min-h-[70px]"
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setReasonFor(null)} disabled={record.isPending}>
              {t.nurse.vitalsForm.cancel}
            </Button>
            <Button
              disabled={reason.trim() === "" || record.isPending}
              onClick={() => reasonFor && record.mutate({ id: reasonFor.dose.id, body: { action: reasonFor.action, reason: reason.trim() } })}
            >
              {record.isPending ? (
                <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />
              ) : null}
              {reasonFor?.action === "held" ? m.hold : m.miss}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

const SEVERITY_STYLE: Record<string, string> = {
  low: "bg-amber-100 text-amber-800 border-amber-300",
  medium: "bg-orange-100 text-orange-800 border-orange-300",
  high: "bg-rose-100 text-rose-800 border-rose-300",
  critical: "bg-red-200 text-red-900 border-red-400",
};

/** Ward-level strip of open escalations with one-tap acknowledge. */
function EscalationsStrip() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const e = t.nurse.escalate;
  const { data } = useQuery({
    queryKey: ["nurse", "escalations"],
    queryFn: () => nurseApi.listEscalations("open"),
    refetchInterval: REFETCH_MS,
  });
  const ack = useMutation({
    mutationFn: (id: string) => nurseApi.acknowledgeEscalation(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["nurse", "escalations"] }),
  });

  if (!data || data.length === 0) return null;
  return (
    <div className="mb-4 space-y-2">
      {data.map((esc: ClinicalEscalation) => (
        <div
          key={esc.id}
          className={cn(
            "flex flex-wrap items-center gap-2 rounded-lg border px-3 py-2",
            SEVERITY_STYLE[esc.severity] ?? "bg-muted"
          )}
        >
          <Siren className="h-4 w-4 shrink-0" aria-hidden />
          <span className="text-[10px] font-bold uppercase tracking-wider">
            {e.severity[esc.severity as keyof typeof e.severity] ?? esc.severity}
          </span>
          <span className="text-sm font-medium">{esc.patient_name} · {esc.bed}</span>
          <span className="text-xs">{esc.reason}</span>
          {esc.vitals_summary && (
            <span className="text-[11px] opacity-80">({esc.vitals_summary})</span>
          )}
          <Button
            size="sm" variant="ghost" className="h-7 px-2 text-[11px] ml-auto"
            disabled={ack.isPending}
            onClick={() => ack.mutate(esc.id)}
          >
            <Check className="h-3 w-3 mr-1" aria-hidden />{e.acknowledge}
          </Button>
        </div>
      ))}
    </div>
  );
}

/** Per-patient chart modal — care-plan checklist + intake/output charting. */
function PatientChartModal({
  patient,
  onClose,
}: {
  patient: NurseWardPatient | null;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const c = t.nurse.chart;
  const admissionId = patient?.id ?? "";
  const [newItem, setNewItem] = useState("");
  const [category, setCategory] = useState("intervention");
  const [io, setIo] = useState({ kind: "intake", event_type: "iv", volume_ml: "" });

  const carePlan = useQuery({
    queryKey: ["nurse", "care-plan", admissionId],
    queryFn: () => nurseApi.carePlan(admissionId),
    enabled: patient !== null,
  });
  const ioSummary = useQuery({
    queryKey: ["nurse", "io", admissionId],
    queryFn: () => nurseApi.io(admissionId),
    enabled: patient !== null,
  });

  const addItem = useMutation({
    mutationFn: () => nurseApi.addCarePlanItem(admissionId, { description: newItem.trim(), category }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "care-plan", admissionId] });
      setNewItem("");
    },
  });
  const toggleItem = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      nurseApi.updateCarePlanItem(id, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["nurse", "care-plan", admissionId] }),
  });
  const addIO = useMutation({
    mutationFn: () =>
      nurseApi.recordIO(admissionId, {
        kind: io.kind, event_type: io.event_type, volume_ml: Number(io.volume_ml),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "io", admissionId] });
      setIo((s) => ({ ...s, volume_ml: "" }));
    },
  });

  const selectCls =
    "h-8 rounded-md border bg-background px-2 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30";

  return (
    <Dialog open={patient !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-primary" aria-hidden />
            {c.title}
            {patient && <span className="text-muted-foreground font-normal">· {patient.patient_name} · {patient.bed}</span>}
          </DialogTitle>
        </DialogHeader>

        {/* Care plan */}
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2 flex items-center gap-1.5">
            <ClipboardList className="h-3.5 w-3.5" aria-hidden />{c.carePlan}
          </h4>
          <div className="space-y-1.5">
            {carePlan.data?.length ? (
              carePlan.data.map((it: CarePlanItem) => (
                <div key={it.id} className="flex items-center gap-2 text-sm">
                  <button
                    onClick={() => toggleItem.mutate({ id: it.id, status: it.status === "met" ? "open" : "met" })}
                    className={cn(
                      "h-4 w-4 rounded border flex items-center justify-center shrink-0",
                      it.status === "met" ? "bg-emerald-500 border-emerald-500 text-white" : "border-muted-foreground/40"
                    )}
                    aria-label="toggle"
                  >
                    {it.status === "met" && <Check className="h-3 w-3" aria-hidden />}
                  </button>
                  <span className={cn("flex-1", it.status === "met" && "line-through text-muted-foreground")}>
                    {it.description}
                  </span>
                  <span className="text-[10px] text-muted-foreground">
                    {c.categories[it.category as keyof typeof c.categories] ?? it.category}
                  </span>
                </div>
              ))
            ) : (
              <p className="text-xs text-muted-foreground">{c.noCarePlan}</p>
            )}
          </div>
          <div className="flex items-center gap-1.5 mt-2">
            <select className={selectCls} value={category} onChange={(ev) => setCategory(ev.target.value)}>
              {(["goal", "intervention", "observation", "education"] as const).map((cat) => (
                <option key={cat} value={cat}>{c.categories[cat]}</option>
              ))}
            </select>
            <Input
              value={newItem}
              onChange={(ev) => setNewItem(ev.target.value)}
              placeholder={c.itemPlaceholder}
              className="h-8 flex-1"
            />
            <Button
              size="sm" className="h-8 px-2.5 text-xs"
              disabled={newItem.trim() === "" || addItem.isPending}
              onClick={() => addItem.mutate()}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
            </Button>
          </div>
        </div>

        {/* Intake / Output */}
        <div className="border-t pt-3">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2 flex items-center gap-1.5">
            <ArrowDownUp className="h-3.5 w-3.5" aria-hidden />{c.io}
          </h4>
          <div className="grid grid-cols-3 gap-2 mb-2 text-center">
            <div className="rounded-lg bg-sky-50 py-1.5">
              <p className="text-[10px] text-muted-foreground uppercase">{c.intake}</p>
              <p className="text-sm font-bold tabular-nums text-sky-700">{ioSummary.data?.intake_ml ?? 0}</p>
            </div>
            <div className="rounded-lg bg-amber-50 py-1.5">
              <p className="text-[10px] text-muted-foreground uppercase">{c.output}</p>
              <p className="text-sm font-bold tabular-nums text-amber-700">{ioSummary.data?.output_ml ?? 0}</p>
            </div>
            <div className="rounded-lg bg-muted py-1.5">
              <p className="text-[10px] text-muted-foreground uppercase">{c.balance}</p>
              <p className="text-sm font-bold tabular-nums">{ioSummary.data?.balance_ml ?? 0}</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <select className={selectCls} value={io.kind} onChange={(ev) => setIo((s) => ({ ...s, kind: ev.target.value }))}>
              <option value="intake">{c.intake}</option>
              <option value="output">{c.output}</option>
            </select>
            <Input
              value={io.event_type}
              onChange={(ev) => setIo((s) => ({ ...s, event_type: ev.target.value }))}
              placeholder={c.type}
              className="h-8 w-24"
            />
            <Input
              type="number" min={1} value={io.volume_ml}
              onChange={(ev) => setIo((s) => ({ ...s, volume_ml: ev.target.value }))}
              placeholder={c.volume}
              className="h-8 flex-1"
            />
            <Button
              size="sm" className="h-8 px-2.5 text-xs"
              disabled={io.volume_ml.trim() === "" || Number(io.volume_ml) <= 0 || addIO.isPending}
              onClick={() => addIO.mutate()}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Escalate-to-attending dialog (severity auto-graded server-side). */
function EscalateDialog({
  patient,
  onClose,
}: {
  patient: NurseWardPatient | null;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const e = t.nurse.escalate;
  const [reason, setReason] = useState("");

  const raise = useMutation({
    mutationFn: () => nurseApi.raiseEscalation(patient!.id, { reason: reason.trim() }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["nurse", "escalations"] });
      toast({ title: e.raised });
      setReason("");
      onClose();
    },
  });

  return (
    <Dialog open={patient !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Siren className="h-4 w-4 text-rose-600" aria-hidden />
            {e.title}
            {patient && <span className="text-muted-foreground font-normal">· {patient.patient_name}</span>}
          </DialogTitle>
        </DialogHeader>
        <div>
          <label className="text-[11px] font-medium text-muted-foreground">{e.reason}</label>
          <Textarea
            value={reason}
            onChange={(ev) => setReason(ev.target.value)}
            placeholder={e.reasonPlaceholder}
            className="mt-1 min-h-[70px]"
          />
          <p className="text-[11px] text-muted-foreground mt-1.5 flex items-center gap-1">
            <ShieldCheck className="h-3 w-3" aria-hidden />{e.severityAuto}
          </p>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={raise.isPending}>
            {t.nurse.vitalsForm.cancel}
          </Button>
          <Button
            className="bg-rose-600 hover:bg-rose-700"
            disabled={reason.trim() === "" || raise.isPending}
            onClick={() => raise.mutate()}
          >
            {raise.isPending ? (
              <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden />
            ) : (
              <Siren className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            )}
            {e.raise}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function NursePortalInner() {
  const { t, isHindi } = useI18n();
  const [tab, setTab] = useState<Tab>("ward");
  const [showTaskModal, setShowTaskModal] = useState(false);
  const [chartFor, setChartFor] = useState<NurseWardPatient | null>(null);
  const [escalateFor, setEscalateFor] = useState<NurseWardPatient | null>(null);
  const [recordFor, setRecordFor] = useState<NurseWardPatient | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["nurse", "dashboard"],
    queryFn: () => nurseApi.dashboard(),
    refetchInterval: REFETCH_MS,
  });

  const tabs: { key: Tab; label: string; icon: typeof Users }[] = [
    { key: "ward",     label: t.nurse.tabs.ward,     icon: BedDouble },
    { key: "tasks",    label: t.nurse.tabs.tasks,    icon: ClipboardCheck },
    { key: "vitals",   label: t.nurse.tabs.vitals,   icon: Activity },
    { key: "meds",     label: t.nurse.tabs.meds,     icon: Pill },
    { key: "handover", label: t.nurse.tabs.handover, icon: ClipboardList },
  ];

  return (
    <div>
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
            <>
              <EscalationsStrip />
              <WardBoard
                patients={data.ward_patients}
                onRecord={setRecordFor}
                onChart={setChartFor}
                onEscalate={setEscalateFor}
              />
            </>
          )}

          {tab === "tasks" && (
            <Card>
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <ClipboardCheck className="h-4 w-4 text-primary" aria-hidden />
                    {t.nurse.tasks}
                  </CardTitle>
                  <Button
                    size="sm"
                    className="text-xs"
                    disabled={data.ward_patients.length === 0}
                    onClick={() => setShowTaskModal(true)}
                  >
                    <Plus className="h-3.5 w-3.5 mr-1" aria-hidden />
                    {t.nurse.taskForm.newTask}
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                <TaskList tasks={data.tasks} />
              </CardContent>
            </Card>
          )}

          {tab === "meds" && <MedsPanel />}

          {tab === "handover" && <HandoverPanel />}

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

      <VitalsModal patient={recordFor} onClose={() => setRecordFor(null)} />
      <TaskModal
        open={showTaskModal}
        wardPatients={data?.ward_patients ?? []}
        onClose={() => setShowTaskModal(false)}
      />
      <PatientChartModal patient={chartFor} onClose={() => setChartFor(null)} />
      <EscalateDialog patient={escalateFor} onClose={() => setEscalateFor(null)} />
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
