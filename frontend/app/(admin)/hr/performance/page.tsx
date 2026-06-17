"use client";

/**
 * Performance / PMS — /hr/performance (HR programme Phase 2).
 *
 * Gated to hr_manager / admin. Cycles on the left; selecting one lists its
 * appraisals. Opening an appraisal shows the manager-review panel: goal
 * ratings, an **AI-drafted summary** the manager Accepts/Rejects (HITL — never
 * auto-applied), and finalisation (computes the weighted overall). Completed
 * appraisals feed the NABH HRM appraisal evidence element (A3).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Sparkles, Check, X, Loader2, ClipboardList, Star } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { performanceApi, hrApi, ApiError } from "@/lib/api";
import type { AppraisalInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.performance.status as Record<string, string>)[status] ?? status;
  const variant = status === "completed" ? "default" : "secondary";
  return <Badge variant={variant}>{label}</Badge>;
}

function PerformanceInner() {
  const { t } = useI18n();
  const c = t.performance;
  const qc = useQueryClient();
  const [cycleId, setCycleId] = useState<string | null>(null);
  const [appraisalId, setAppraisalId] = useState<string | null>(null);
  const [showCycleForm, setShowCycleForm] = useState(false);
  const [showOpenForm, setShowOpenForm] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cycles = useQuery({ queryKey: ["hr", "performance", "cycles"], queryFn: () => performanceApi.listCycles() });
  const appraisals = useQuery({
    queryKey: ["hr", "performance", "appraisals", cycleId],
    queryFn: () => performanceApi.listAppraisals({ cycle_id: cycleId as string }),
    enabled: !!cycleId,
  });
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));
  const invalidate = () => qc.invalidateQueries({ queryKey: ["hr", "performance"] });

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

      <div className="grid gap-5 md:grid-cols-[260px_1fr]">
        {/* Cycles */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm font-semibold">{c.cycles}</p>
            <Button size="sm" variant="outline" onClick={() => setShowCycleForm((v) => !v)}>
              <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.newCycle}
            </Button>
          </div>
          {showCycleForm && <CycleForm onDone={() => { setShowCycleForm(false); invalidate(); }} onError={onErr} />}
          {cycles.isLoading ? <Skeleton className="h-32 w-full rounded-xl" />
            : !cycles.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noCycles}</p>
            : (
              <div className="space-y-2">
                {cycles.data.map((cy) => (
                  <button
                    key={cy.id}
                    onClick={() => { setCycleId(cy.id); setAppraisalId(null); setShowOpenForm(false); }}
                    className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                      cycleId === cy.id && "border-primary bg-accent/50")}
                  >
                    <p className="font-medium text-sm">{cy.name}</p>
                    <p className="text-xs text-muted-foreground">{cy.period_label ?? ""} · {cy.appraisal_count ?? 0} {c.appraisalCount}</p>
                  </button>
                ))}
              </div>
            )}
        </div>

        {/* Appraisals / review */}
        <div className="space-y-3">
          {!cycleId ? (
            <Card><CardContent className="flex flex-col items-center gap-2 py-16 text-muted-foreground">
              <ClipboardList className="h-8 w-8" aria-hidden /><p className="text-sm">{c.selectCycle}</p>
            </CardContent></Card>
          ) : appraisalId ? (
            <AppraisalReview
              appraisalId={appraisalId}
              onBack={() => setAppraisalId(null)}
              onChanged={invalidate}
              onError={onErr}
            />
          ) : (
            <>
              <div className="flex items-center justify-between">
                <p className="text-sm font-semibold">{c.appraisals}</p>
                <Button size="sm" variant="outline" onClick={() => setShowOpenForm((v) => !v)}>
                  <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.openAppraisal}
                </Button>
              </div>
              {showOpenForm && (
                <OpenAppraisalForm cycleId={cycleId} onDone={() => { setShowOpenForm(false); invalidate(); }} onError={onErr} />
              )}
              {appraisals.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
                : !appraisals.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noAppraisals}</p>
                : (
                  <div className="space-y-2">
                    {appraisals.data.map((a) => (
                      <button key={a.id} onClick={() => setAppraisalId(a.id)}
                        className="w-full flex items-center justify-between rounded-lg border px-3 py-2.5 text-left hover:bg-accent/40">
                        <span className="font-medium text-sm">{a.employee_name}</span>
                        <span className="flex items-center gap-2">
                          {a.overall_rating != null && <span className="text-xs text-muted-foreground">{c.overall} {a.overall_rating}</span>}
                          <StatusBadge status={a.status} />
                        </span>
                      </button>
                    ))}
                  </div>
                )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function CycleForm({ onDone, onError }: { onDone: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.performance;
  const [name, setName] = useState("");
  const [period, setPeriod] = useState("");
  const mut = useMutation({
    mutationFn: () => performanceApi.createCycle({ name, period_label: period || null }),
    onError, onSuccess: onDone,
  });
  return (
    <Card><CardContent className="space-y-2 p-3">
      <Input placeholder={c.cycleName} value={name} onChange={(e) => setName(e.target.value)} />
      <Input placeholder={c.periodLabel} value={period} onChange={(e) => setPeriod(e.target.value)} />
      <Button size="sm" disabled={!name || mut.isPending} onClick={() => mut.mutate()}>
        {mut.isPending ? c.creating : c.create}
      </Button>
    </CardContent></Card>
  );
}

function OpenAppraisalForm({ cycleId, onDone, onError }: { cycleId: string; onDone: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.performance;
  const [employeeId, setEmployeeId] = useState("");
  const [goals, setGoals] = useState<string[]>([""]);
  const employees = useQuery({ queryKey: ["hr", "employees", "pms"], queryFn: () => hrApi.listEmployees({ size: 100 }) });
  const mut = useMutation({
    mutationFn: () => performanceApi.openAppraisal({
      cycle_id: cycleId, employee_id: employeeId,
      goals: goals.filter((g) => g.trim()).map((title) => ({ title })),
    }),
    onError, onSuccess: onDone,
  });
  return (
    <Card><CardContent className="space-y-2 p-3">
      <select value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} aria-label={c.employee}
        className="w-full rounded-md border bg-background px-3 py-2 text-sm">
        <option value="">{c.employee}</option>
        {employees.data?.items.map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}
      </select>
      <p className="text-xs text-muted-foreground">{c.goals}</p>
      {goals.map((g, i) => (
        <Input key={i} placeholder={c.goalTitle} value={g}
          onChange={(e) => setGoals((arr) => arr.map((x, j) => j === i ? e.target.value : x))} />
      ))}
      <Button size="sm" variant="ghost" onClick={() => setGoals((g) => [...g, ""])}>
        <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.addGoal}
      </Button>
      <Button size="sm" disabled={!employeeId || mut.isPending} onClick={() => mut.mutate()}>
        {mut.isPending ? c.creating : c.openAppraisal}
      </Button>
    </CardContent></Card>
  );
}

function AppraisalReview({
  appraisalId, onBack, onChanged, onError,
}: { appraisalId: string; onBack: () => void; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.performance;
  const qc = useQueryClient();
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [mgrRating, setMgrRating] = useState<string>("");
  const [mgrComments, setMgrComments] = useState<string>("");

  const a = useQuery({ queryKey: ["hr", "performance", "appraisal", appraisalId], queryFn: () => performanceApi.getAppraisal(appraisalId) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["hr", "performance", "appraisal", appraisalId] }); onChanged(); };

  const gen = useMutation({ mutationFn: () => performanceApi.generateSummary(appraisalId), onError, onSuccess: refresh });
  const decide = useMutation({
    mutationFn: (action: "accept" | "reject") => performanceApi.decideSummary(appraisalId, action),
    onError,
    onSuccess: (res) => { if (res.manager_comments) setMgrComments(res.manager_comments); refresh(); },
  });
  const finalize = useMutation({
    mutationFn: () => performanceApi.managerReview(appraisalId, {
      manager_rating: mgrRating ? Number(mgrRating) : null,
      manager_comments: mgrComments || null,
      goals: Object.entries(ratings).map(([goal_id, rating]) => ({ goal_id, rating })),
    }),
    onError, onSuccess: refresh,
  });

  if (a.isLoading || !a.data) return <Skeleton className="h-72 w-full rounded-xl" />;
  const ap: AppraisalInfo = a.data;
  const editable = ap.status === "manager_review";
  const completed = ap.status === "completed";

  return (
    <Card><CardContent className="p-5 space-y-4">
      <div className="flex items-center justify-between">
        <button onClick={onBack} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-primary">
          <ArrowLeft className="h-4 w-4" aria-hidden /> {c.appraisals}
        </button>
        <StatusBadge status={ap.status} />
      </div>
      <div>
        <h2 className="text-lg font-bold">{ap.employee_name}</h2>
        {completed && ap.overall_rating != null && (
          <p className="text-sm text-muted-foreground inline-flex items-center gap-1">
            <Star className="h-4 w-4 text-amber-500" aria-hidden /> {c.overall}: {ap.overall_rating} / 5
          </p>
        )}
      </div>

      {/* Goals */}
      <div className="space-y-2">
        <p className="text-sm font-semibold">{c.goals}</p>
        {ap.goals.map((g) => (
          <div key={g.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2">
            <div className="min-w-0">
              <p className="text-sm font-medium">{g.title}</p>
              <p className="text-xs text-muted-foreground">
                {c.selfLabel}: {g.self_rating ?? "—"} · {c.weight}: {g.weight}
                {g.manager_rating != null && ` · ${c.mgrLabel}: ${g.manager_rating}`}
              </p>
            </div>
            {editable && (
              <Input type="number" min={1} max={5} step={0.5} className="w-20" aria-label={c.rate}
                defaultValue={g.manager_rating ?? undefined}
                onChange={(e) => setRatings((r) => ({ ...r, [g.id]: Number(e.target.value) }))} />
            )}
          </div>
        ))}
      </div>

      {ap.self_comments && (
        <div className="text-sm"><span className="text-muted-foreground">{c.selfComments}: </span>{ap.self_comments}</div>
      )}

      {/* AI summary HITL */}
      {!completed && ap.status !== "self_review" && (
        <div className="rounded-lg border border-primary/30 bg-primary/5 p-3">
          <div className="flex items-center justify-between mb-2">
            <span className="inline-flex items-center gap-2 text-sm font-semibold">
              <Sparkles className="h-4 w-4 text-primary" aria-hidden /> {c.aiSummary}
              {ap.ai_summary_status === "pending" && <Badge className="text-[10px] bg-primary/15 text-primary hover:bg-primary/15">{c.aiBadge}</Badge>}
            </span>
            {ap.ai_summary_status !== "pending" && (
              <Button size="sm" variant="outline" disabled={gen.isPending} onClick={() => gen.mutate()}>
                {gen.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Sparkles className="h-4 w-4 mr-1" aria-hidden />}
                {gen.isPending ? c.generating : c.generateSummary}
              </Button>
            )}
          </div>
          {ap.ai_summary_status === "pending" && ap.ai_summary_draft && (
            <>
              <p className="text-xs text-muted-foreground mb-2">{c.reviewNote}</p>
              <p className="text-sm bg-background rounded-md border p-2 mb-2">{ap.ai_summary_draft}</p>
              <div className="flex gap-2">
                <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate("accept")}>
                  <Check className="h-4 w-4 mr-1" aria-hidden /> {c.accept}
                </Button>
                <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate("reject")}>
                  <X className="h-4 w-4 mr-1" aria-hidden /> {c.reject}
                </Button>
              </div>
            </>
          )}
          {ap.ai_summary_status === "accepted" && <p className="text-xs text-emerald-600">{c.accepted}</p>}
        </div>
      )}

      {/* Manager finalize */}
      {editable ? (
        <div className="space-y-2 border-t pt-3">
          <label className="text-sm font-medium">{c.managerRating}</label>
          <Input type="number" min={1} max={5} step={0.5} className="w-24" value={mgrRating}
            onChange={(e) => setMgrRating(e.target.value)} aria-label={c.managerRating} />
          <label className="text-sm font-medium">{c.managerComments}</label>
          <textarea rows={3} value={mgrComments} onChange={(e) => setMgrComments(e.target.value)}
            className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
          <Button disabled={finalize.isPending} onClick={() => finalize.mutate()}>
            {finalize.isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-2" aria-hidden />}
            {c.finalize}
          </Button>
        </div>
      ) : completed ? (
        <div className="border-t pt-3 text-sm">
          {ap.manager_comments && <p>{ap.manager_comments}</p>}
          <p className="text-xs text-muted-foreground mt-1">{c.completedNote}</p>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground border-t pt-3">{c.awaitingManager}… ({c.status.self_review})</p>
      )}
    </CardContent></Card>
  );
}

export default function HRPerformancePage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <PerformanceInner />
    </AdminGuard>
  );
}
