"use client";

/**
 * Exit + auto-FnF — /hr/exits (HR programme Phase 2 capstone).
 *
 * Gated to hr_manager / payroll_admin / finance / admin. Lists exits; selecting
 * one shows the department clearance checklist and the Full & Final panel. The
 * settlement auto-pulls the employee's outstanding loans (recovery) and
 * approved-unpaid reimbursements (payable); HR enters the remaining earnings,
 * approves, then pays — which marks the employee exited.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, DoorOpen, Check, X, Loader2, Calculator, BadgeCheck } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { exitApi, hrApi, ApiError } from "@/lib/api";
import type { ExitCaseInfo } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const STATUSES = ["clearance", "settlement", "completed", "cancelled"] as const;
const EXIT_TYPES = ["resignation", "termination", "retirement", "end_of_contract", "absconding"] as const;

function CaseStatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.exits.status as Record<string, string>)[status] ?? status;
  return <Badge variant={status === "completed" ? "default" : status === "cancelled" ? "destructive" : "secondary"}>{label}</Badge>;
}

function ExitsInner() {
  const { t } = useI18n();
  const c = t.exits;
  const [filter, setFilter] = useState<string>("clearance");
  const [caseId, setCaseId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  const cases = useQuery({ queryKey: ["hr", "exits", filter], queryFn: () => exitApi.listCases(filter || undefined) });

  return (
    <div className="max-w-5xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {c.back}
      </Link>
      <div className="flex items-start justify-between gap-3 mb-5">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
          <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
        </div>
        <Button size="sm" onClick={() => setShowForm((v) => !v)}>{c.newCase}</Button>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}
      {showForm && <CaseForm onDone={(id) => { setShowForm(false); setCaseId(id); }} onError={onErr} />}

      <div className="flex flex-wrap gap-1 my-4">
        {STATUSES.map((s) => (
          <button key={s} onClick={() => { setFilter(s); setCaseId(null); }}
            className={cn("px-3 py-1.5 text-sm rounded-md border transition-colors",
              filter === s ? "border-primary bg-accent/50 text-primary" : "text-muted-foreground hover:bg-accent/40")}>
            {(c.status as Record<string, string>)[s]}
          </button>
        ))}
      </div>

      <div className="grid gap-5 md:grid-cols-[280px_1fr]">
        <div>
          {cases.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
            : !cases.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noCases}</p>
            : (
              <div className="space-y-2">
                {cases.data.map((cs) => (
                  <button key={cs.id} onClick={() => setCaseId(cs.id)}
                    className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                      caseId === cs.id && "border-primary bg-accent/50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-sm truncate">{cs.employee_name}</span>
                      <CaseStatusBadge status={cs.status} />
                    </div>
                    <p className="text-xs text-muted-foreground">{(c.types as Record<string, string>)[cs.exit_type] ?? cs.exit_type}</p>
                  </button>
                ))}
              </div>
            )}
        </div>

        <div>
          {caseId ? <CaseDetail caseId={caseId} onChanged={() => cases.refetch()} onError={onErr} />
            : (
              <Card><CardContent className="flex flex-col items-center gap-2 py-16 text-muted-foreground">
                <DoorOpen className="h-8 w-8" aria-hidden /><p className="text-sm">{c.selectCase}</p>
              </CardContent></Card>
            )}
        </div>
      </div>
    </div>
  );
}

function CaseForm({ onDone, onError }: { onDone: (id: string) => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.exits;
  const [employeeId, setEmployeeId] = useState("");
  const [type, setType] = useState<string>("resignation");
  const [lwd, setLwd] = useState("");
  const [reason, setReason] = useState("");
  const employees = useQuery({ queryKey: ["hr", "employees", "exit"], queryFn: () => hrApi.listEmployees({ size: 100 }) });

  const create = useMutation({
    mutationFn: () => exitApi.createCase({
      employee_id: employeeId, exit_type: type, last_working_day: lwd || null,
      reason: reason || null, seed_clearance: true,
    }),
    onError, onSuccess: (cs) => onDone(cs.id),
  });

  return (
    <Card><CardContent className="grid gap-2 p-3 sm:grid-cols-2">
      <select value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} aria-label={c.employee}
        className="rounded-md border bg-background px-3 py-2 text-sm sm:col-span-2">
        <option value="">{c.employee}</option>
        {employees.data?.items.map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}
      </select>
      <select value={type} onChange={(e) => setType(e.target.value)} aria-label={c.exitType}
        className="rounded-md border bg-background px-3 py-2 text-sm">
        {EXIT_TYPES.map((et) => <option key={et} value={et}>{(c.types as Record<string, string>)[et]}</option>)}
      </select>
      <Input type="date" value={lwd} onChange={(e) => setLwd(e.target.value)} aria-label={c.lastWorkingDay} />
      <Input className="sm:col-span-2" placeholder={c.reason} value={reason} onChange={(e) => setReason(e.target.value)} />
      <Button size="sm" className="sm:col-span-2 w-fit" disabled={!employeeId || create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? c.creating : c.create}
      </Button>
    </CardContent></Card>
  );
}

function CaseDetail({ caseId, onChanged, onError }: { caseId: string; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.exits;
  const qc = useQueryClient();
  const detail = useQuery({ queryKey: ["hr", "exit", caseId], queryFn: () => exitApi.getCase(caseId) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["hr", "exit", caseId] }); onChanged(); };

  const clearItem = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => exitApi.updateClearance(id, status),
    onError, onSuccess: refresh,
  });
  const approve = useMutation({ mutationFn: () => exitApi.approveSettlement(caseId), onError, onSuccess: refresh });
  const complete = useMutation({ mutationFn: () => exitApi.complete(caseId), onError, onSuccess: refresh });

  if (detail.isLoading || !detail.data) return <Skeleton className="h-96 w-full rounded-xl" />;
  const cs: ExitCaseInfo = detail.data;
  const done = cs.status === "completed";

  return (
    <Card><CardContent className="p-5 space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-lg font-bold">{cs.employee_name}</h2>
          <p className="text-sm text-muted-foreground">
            {(c.types as Record<string, string>)[cs.exit_type] ?? cs.exit_type}
            {cs.last_working_day ? ` · ${cs.last_working_day}` : ""}
          </p>
        </div>
        <CaseStatusBadge status={cs.status} />
      </div>

      {/* Clearance */}
      <div className="space-y-2">
        <p className="text-sm font-semibold">{c.clearance}</p>
        {!cs.clearance_complete && <p className="text-xs text-muted-foreground">{c.clearAll}</p>}
        {cs.clearance_items.map((item) => (
          <div key={item.id} className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2">
            <span className="text-sm">{item.department}</span>
            <span className="flex items-center gap-1.5">
              {item.status === "cleared" ? <Badge className="bg-emerald-100 text-emerald-700 hover:bg-emerald-100">{c.cleared}</Badge>
                : item.status === "blocked" ? <Badge variant="destructive">{c.blocked}</Badge>
                : <Badge variant="secondary">{c.pending}</Badge>}
              {!done && item.status !== "cleared" && (
                <Button size="sm" variant="outline" disabled={clearItem.isPending} onClick={() => clearItem.mutate({ id: item.id, status: "cleared" })}>
                  <Check className="h-3.5 w-3.5" aria-hidden />
                </Button>
              )}
            </span>
          </div>
        ))}
      </div>

      {/* Settlement */}
      {cs.clearance_complete && (
        <SettlementPanel cs={cs} onChanged={refresh} onError={onError}
          onApprove={() => approve.mutate()} onComplete={() => complete.mutate()}
          approving={approve.isPending} completing={complete.isPending} />
      )}
    </CardContent></Card>
  );
}

function SettlementPanel({
  cs, onChanged, onError, onApprove, onComplete, approving, completing,
}: {
  cs: ExitCaseInfo; onChanged: () => void; onError: (e: unknown) => void;
  onApprove: () => void; onComplete: () => void; approving: boolean; completing: boolean;
}) {
  const { t } = useI18n();
  const c = t.exits;
  const [f, setF] = useState({ salary: "", leave: "", gratuity: "", bonus: "", notice: "", other: "" });
  const set = (k: keyof typeof f, v: string) => setF((p) => ({ ...p, [k]: v }));
  const r = (v: string) => Math.round((parseFloat(v) || 0) * 100);

  const compute = useMutation({
    mutationFn: () => exitApi.computeSettlement(cs.id, {
      final_salary_paise: r(f.salary), leave_encashment_paise: r(f.leave), gratuity_paise: r(f.gratuity),
      bonus_paise: r(f.bonus), notice_recovery_paise: r(f.notice), other_deduction_paise: r(f.other),
    }),
    onError, onSuccess: onChanged,
  });

  const computed = cs.settlement_status !== "pending";
  const editable = cs.status !== "completed" && cs.settlement_status !== "paid";

  return (
    <div className="border-t pt-3 space-y-3">
      <p className="text-sm font-semibold">{c.settlement}</p>

      {editable && (
        <div className="grid grid-cols-2 gap-2">
          <Input type="number" min={0} step="0.01" placeholder={c.finalSalary} value={f.salary} onChange={(e) => set("salary", e.target.value)} />
          <Input type="number" min={0} step="0.01" placeholder={c.leaveEncashment} value={f.leave} onChange={(e) => set("leave", e.target.value)} />
          <Input type="number" min={0} step="0.01" placeholder={c.gratuity} value={f.gratuity} onChange={(e) => set("gratuity", e.target.value)} />
          <Input type="number" min={0} step="0.01" placeholder={c.bonus} value={f.bonus} onChange={(e) => set("bonus", e.target.value)} />
          <Input type="number" min={0} step="0.01" placeholder={c.noticeRecovery} value={f.notice} onChange={(e) => set("notice", e.target.value)} />
          <Input type="number" min={0} step="0.01" placeholder={c.otherDeduction} value={f.other} onChange={(e) => set("other", e.target.value)} />
          <Button size="sm" className="col-span-2 w-fit" disabled={compute.isPending} onClick={() => compute.mutate()}>
            {compute.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Calculator className="h-4 w-4 mr-1" aria-hidden />}
            {computed ? c.recompute : c.compute}
          </Button>
        </div>
      )}

      {computed && (
        <div className="rounded-lg border bg-muted/30 p-3 text-sm space-y-1">
          <Row label={c.finalSalary.replace(" (₹)", "")} v={cs.final_salary_paise} />
          <Row label={c.leaveEncashment.replace(" (₹)", "")} v={cs.leave_encashment_paise} />
          {cs.gratuity_paise > 0 && <Row label={c.gratuity.replace(" (₹)", "")} v={cs.gratuity_paise} />}
          {cs.bonus_paise > 0 && <Row label={c.bonus.replace(" (₹)", "")} v={cs.bonus_paise} />}
          <Row label={c.reimbursementPayable} v={cs.reimbursement_payable_paise} auto />
          <div className="border-t my-1" />
          <Row label={c.loanRecovery} v={-cs.loan_recovery_paise} auto />
          {cs.notice_recovery_paise > 0 && <Row label={c.noticeRecovery.replace(" (₹)", "")} v={-cs.notice_recovery_paise} />}
          {cs.other_deduction_paise > 0 && <Row label={c.otherDeduction.replace(" (₹)", "")} v={-cs.other_deduction_paise} />}
          <div className="border-t my-1" />
          <div className="flex items-center justify-between font-bold">
            <span>{c.net}</span><span>{formatINR(cs.net_settlement_paise, 2)}</span>
          </div>
        </div>
      )}

      {/* Approve / pay */}
      {cs.settlement_status === "computed" && (
        <Button disabled={approving} onClick={onApprove}>
          {approving ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
          {c.approve}
        </Button>
      )}
      {cs.settlement_status === "approved" && (
        <Button disabled={completing} onClick={onComplete}>
          {completing ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <BadgeCheck className="h-4 w-4 mr-1" aria-hidden />}
          {c.pay}
        </Button>
      )}
      {cs.settlement_status === "paid" && (
        <p className="text-sm text-emerald-600 inline-flex items-center gap-1.5">
          <BadgeCheck className="h-4 w-4" aria-hidden /> {c.settledNote}
        </p>
      )}
    </div>
  );
}

function Row({ label, v, auto }: { label: string; v: number; auto?: boolean }) {
  const { t } = useI18n();
  return (
    <div className="flex items-center justify-between">
      <span className="text-muted-foreground">
        {label}{auto && <span className="ml-1 text-[10px] uppercase tracking-wide text-primary">{t.exits.autoPulled}</span>}
      </span>
      <span className={v < 0 ? "text-destructive" : ""}>{formatINR(v, 2)}</span>
    </div>
  );
}

export default function HRExitsPage() {
  return (
    <AdminGuard allow={["hr_manager", "payroll_admin", "finance", "admin"]} portal="employee">
      <ExitsInner />
    </AdminGuard>
  );
}
