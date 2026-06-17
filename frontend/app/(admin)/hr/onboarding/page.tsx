"use client";

/**
 * Onboarding — /hr/onboarding (HR programme Phase 2).
 *
 * Gated to hr_manager / admin. Cases on the left; selecting one shows its
 * checklist with the human verification gate (submit → verify/reject) and a
 * "Complete → create employee" action once every required task is verified.
 * New hires have no account yet, so there is no ESS surface.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Plus, UserPlus, CheckCircle2, XCircle, Clock, FileText, Loader2, Check, UserCheck,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { onboardingApi, hrApi, ApiError } from "@/lib/api";
import type { OnboardingCaseInfo, OnboardingTaskInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function CaseStatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.onboarding.caseStatus as Record<string, string>)[status] ?? status;
  return <Badge variant={status === "completed" ? "default" : "secondary"}>{label}</Badge>;
}

function OnboardingInner() {
  const { t } = useI18n();
  const c = t.onboarding;
  const [caseId, setCaseId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  const cases = useQuery({ queryKey: ["hr", "onboarding", "cases"], queryFn: () => onboardingApi.listCases() });

  return (
    <div className="max-w-5xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {c.back}
      </Link>
      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
        <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
        <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      <div className="grid gap-5 md:grid-cols-[280px_1fr]">
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm font-semibold">{c.title}</p>
            <Button size="sm" variant="outline" onClick={() => setShowForm((v) => !v)}>
              <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.newCase}
            </Button>
          </div>
          {showForm && <CaseForm onDone={(id) => { setShowForm(false); setCaseId(id); }} onError={onErr} />}
          {cases.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
            : !cases.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noCases}</p>
            : (
              <div className="space-y-2">
                {cases.data.map((cs) => (
                  <button key={cs.id} onClick={() => setCaseId(cs.id)}
                    className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                      caseId === cs.id && "border-primary bg-accent/50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-sm truncate">{cs.full_name}</span>
                      <CaseStatusBadge status={cs.status} />
                    </div>
                    <div className="mt-1.5 flex items-center gap-2">
                      <div className="h-1.5 flex-1 rounded-full bg-muted overflow-hidden">
                        <div className="h-full bg-primary" style={{ width: `${cs.progress.percent}%` }} />
                      </div>
                      <span className="text-[11px] text-muted-foreground">{cs.progress.percent}%</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
        </div>

        <div>
          {caseId ? <CaseDetail caseId={caseId} onError={onErr} />
            : (
              <Card><CardContent className="flex flex-col items-center gap-2 py-16 text-muted-foreground">
                <UserPlus className="h-8 w-8" aria-hidden /><p className="text-sm">{c.selectCase}</p>
              </CardContent></Card>
            )}
        </div>
      </div>
    </div>
  );
}

function CaseForm({ onDone, onError }: { onDone: (id: string) => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.onboarding;
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [designation, setDesignation] = useState("");
  const [join, setJoin] = useState("");
  const employees = useQuery({ queryKey: ["hr", "employees", "onb"], queryFn: () => hrApi.listEmployees({ size: 1 }) });
  const hospitalId = employees.data?.items[0]?.hospital_id;

  const create = useMutation({
    mutationFn: () => onboardingApi.createCase({
      full_name: name, email: email || null, designation_title: designation || null,
      hospital_id: hospitalId as string, join_date: join || null, seed_checklist: true,
    }),
    onError, onSuccess: (cs) => onDone(cs.id),
  });

  return (
    <Card><CardContent className="space-y-2 p-3">
      <Input placeholder={c.fullName} value={name} onChange={(e) => setName(e.target.value)} />
      <Input type="email" placeholder={c.email} value={email} onChange={(e) => setEmail(e.target.value)} />
      <Input placeholder={c.designation} value={designation} onChange={(e) => setDesignation(e.target.value)} />
      <Input type="date" value={join} onChange={(e) => setJoin(e.target.value)} aria-label={c.joinDate} />
      <p className="text-xs text-muted-foreground">{c.seedChecklist}</p>
      <Button size="sm" disabled={!name || !hospitalId || create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? c.creating : c.create}
      </Button>
    </CardContent></Card>
  );
}

function CaseDetail({ caseId, onError }: { caseId: string; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.onboarding;
  const qc = useQueryClient();
  const detail = useQuery({ queryKey: ["hr", "onboarding", "case", caseId], queryFn: () => onboardingApi.getCase(caseId) });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["hr", "onboarding", "case", caseId] });
    qc.invalidateQueries({ queryKey: ["hr", "onboarding", "cases"] });
  };
  const complete = useMutation({ mutationFn: () => onboardingApi.complete(caseId), onError, onSuccess: refresh });

  if (detail.isLoading || !detail.data) return <Skeleton className="h-80 w-full rounded-xl" />;
  const cs: OnboardingCaseInfo = detail.data;
  const completed = cs.status === "completed";

  return (
    <Card><CardContent className="p-5 space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-lg font-bold">{cs.full_name}</h2>
          <p className="text-sm text-muted-foreground">
            {cs.designation_title ?? ""}{cs.join_date ? ` · ${cs.join_date}` : ""}
          </p>
        </div>
        <CaseStatusBadge status={cs.status} />
      </div>

      {/* Progress */}
      <div>
        <div className="flex items-center justify-between text-xs text-muted-foreground mb-1">
          <span>{c.progress}</span>
          <span>{cs.progress.verified_count}/{cs.progress.required_total} {c.verified}</span>
        </div>
        <div className="h-2 rounded-full bg-muted overflow-hidden">
          <div className="h-full bg-primary transition-all" style={{ width: `${cs.progress.percent}%` }} />
        </div>
      </div>

      {/* Checklist */}
      <div className="space-y-2">
        <p className="text-sm font-semibold">{c.checklist}</p>
        {cs.tasks.map((task) => (
          <TaskRow key={task.id} task={task} disabled={completed} onChanged={refresh} onError={onError} />
        ))}
      </div>

      {/* Complete */}
      {completed ? (
        <div className="border-t pt-3 inline-flex items-center gap-2 text-sm text-emerald-600">
          <UserCheck className="h-4 w-4" aria-hidden /> {c.employeeCreated}
        </div>
      ) : (
        <div className="border-t pt-3 space-y-2">
          <p className="text-xs text-muted-foreground">
            {cs.progress.ready_to_complete ? c.readyHint : c.notReadyHint}
          </p>
          <Button disabled={!cs.progress.ready_to_complete || complete.isPending} onClick={() => complete.mutate()}>
            {complete.isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden /> : <UserCheck className="h-4 w-4 mr-2" aria-hidden />}
            {c.completeCase}
          </Button>
        </div>
      )}
    </CardContent></Card>
  );
}

function TaskRow({
  task, disabled, onChanged, onError,
}: { task: OnboardingTaskInfo; disabled: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.onboarding;
  const [docName, setDocName] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");

  const submit = useMutation({
    mutationFn: () => onboardingApi.submitTask(task.id, docName || task.title),
    onError, onSuccess: () => { setDocName(""); onChanged(); },
  });
  const verify = useMutation({
    mutationFn: (action: "verify" | "reject") => onboardingApi.verifyTask(task.id, action, action === "reject" ? note : null),
    onError, onSuccess: () => { setRejecting(false); setNote(""); onChanged(); },
  });

  const icon = task.status === "verified" ? <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden />
    : task.status === "rejected" ? <XCircle className="h-4 w-4 text-destructive" aria-hidden />
    : task.status === "submitted" ? <FileText className="h-4 w-4 text-amber-500" aria-hidden />
    : <Clock className="h-4 w-4 text-muted-foreground" aria-hidden />;

  return (
    <div className="rounded-lg border px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {icon}
          <div className="min-w-0">
            <p className="text-sm font-medium truncate">
              {task.title}{!task.is_required && <span className="text-xs text-muted-foreground"> · optional</span>}
            </p>
            <p className="text-[11px] text-muted-foreground">
              {(c.categories as Record<string, string>)[task.category] ?? task.category}
              {" · "}{(c.assignees as Record<string, string>)[task.assignee] ?? task.assignee}
              {task.document_name ? ` · ${task.document_name}` : ""}
            </p>
          </div>
        </div>
        <Badge variant="secondary" className="shrink-0">{(c.taskStatus as Record<string, string>)[task.status] ?? task.status}</Badge>
      </div>

      {!disabled && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {(task.status === "pending" || task.status === "rejected") && (
            <>
              <Input className="h-8 w-44" placeholder={c.document} value={docName} onChange={(e) => setDocName(e.target.value)} />
              <Button size="sm" variant="outline" disabled={submit.isPending} onClick={() => submit.mutate()}>
                {c.submit}
              </Button>
            </>
          )}
          {task.status === "submitted" && !rejecting && (
            <>
              <Button size="sm" disabled={verify.isPending} onClick={() => verify.mutate("verify")}>
                <Check className="h-4 w-4 mr-1" aria-hidden /> {c.verify}
              </Button>
              <Button size="sm" variant="outline" onClick={() => setRejecting(true)}>{c.reject}</Button>
            </>
          )}
          {task.status === "submitted" && rejecting && (
            <>
              <Input className="h-8 w-44" placeholder={c.rejectReason} value={note} onChange={(e) => setNote(e.target.value)} />
              <Button size="sm" variant="destructive" disabled={verify.isPending} onClick={() => verify.mutate("reject")}>
                {c.reject}
              </Button>
            </>
          )}
        </div>
      )}
      {task.review_note && <p className="mt-1 text-[11px] text-destructive">{task.review_note}</p>}
    </div>
  );
}

export default function HROnboardingPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <OnboardingInner />
    </AdminGuard>
  );
}
