"use client";

/**
 * ESS Leave — /employee/leave (HR programme S2).
 *
 * Balances strip + an apply form + the employee's own requests (with cancel
 * for pending ones). The leave-type dropdown is populated from the balances
 * response, so no separate (HR-gated) leave-types fetch is needed.
 */

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Loader2, AlertCircle, X } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi, type LeaveApplyPayload } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const fieldCls =
  "w-full rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary";

const STATUS_TONE: Record<string, string> = {
  pending: "bg-amber-500/10 text-amber-700",
  approved: "bg-emerald-500/10 text-emerald-700",
  rejected: "bg-red-500/10 text-red-700",
  cancelled: "bg-muted text-muted-foreground",
};

export default function EmployeeLeavePage() {
  const { t, isHindi } = useI18n();
  const l = t.leave;
  const qc = useQueryClient();
  const [form, setForm] = useState<LeaveApplyPayload>({ leave_type_id: "", start_date: "", end_date: "" });
  const [error, setError] = useState("");

  const balances = useQuery({
    queryKey: ["employee", "me", "leave", "balances"],
    queryFn: () => employeeApi.leaveBalances(),
    retry: false,
  });
  const requests = useQuery({
    queryKey: ["employee", "me", "leave", "requests"],
    queryFn: () => employeeApi.leaveRequests(),
    retry: false,
  });

  const apply = useMutation({
    mutationFn: (body: LeaveApplyPayload) => employeeApi.applyLeave(body),
    onSuccess: () => {
      setForm({ leave_type_id: "", start_date: "", end_date: "" });
      setError("");
      qc.invalidateQueries({ queryKey: ["employee", "me", "leave"] });
    },
    onError: () => setError(l.failed),
  });
  const cancel = useMutation({
    mutationFn: (id: string) => employeeApi.cancelLeave(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["employee", "me", "leave"] }),
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.leave_type_id || !form.start_date || !form.end_date) {
      setError(l.required);
      return;
    }
    apply.mutate(form);
  }

  return (
    <div className="max-w-4xl">
      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{l.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{l.subtitle}</p>
      </div>

      {/* Balances */}
      <h2 className="text-sm font-semibold mb-2">{l.balances}</h2>
      {balances.isLoading ? (
        <Skeleton className="h-20 w-full rounded-xl mb-6" />
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-6">
          {(balances.data ?? []).map((b) => (
            <Card key={b.leave_type_id}>
              <CardContent className="p-4">
                <p className="text-xs text-muted-foreground">{b.code} · {b.name_en}</p>
                <p className="text-2xl font-bold mt-1">{b.balance}</p>
                <p className="text-[11px] text-muted-foreground">{b.used}/{b.allocated} {l.used.toLowerCase()}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Apply */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <h2 className="text-sm font-semibold mb-3">{l.apply}</h2>
          <form onSubmit={submit} className="grid sm:grid-cols-4 gap-3 items-end">
            <div className="sm:col-span-1">
              <label className="text-xs font-medium" htmlFor="lt">{l.type}</label>
              <select
                id="lt"
                value={form.leave_type_id}
                onChange={(e) => setForm((f) => ({ ...f, leave_type_id: e.target.value }))}
                className={cn(fieldCls, "mt-1")}
              >
                <option value="">{l.selectType}</option>
                {(balances.data ?? []).map((b) => (
                  <option key={b.leave_type_id} value={b.leave_type_id}>{b.code}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-medium" htmlFor="sd">{l.from}</label>
              <Input id="sd" type="date" className="mt-1"
                value={form.start_date}
                onChange={(e) => setForm((f) => ({ ...f, start_date: e.target.value }))} />
            </div>
            <div>
              <label className="text-xs font-medium" htmlFor="ed">{l.to}</label>
              <Input id="ed" type="date" className="mt-1"
                value={form.end_date}
                onChange={(e) => setForm((f) => ({ ...f, end_date: e.target.value }))} />
            </div>
            <div>
              <Button type="submit" className="w-full" disabled={apply.isPending}>
                {apply.isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                {l.submit}
              </Button>
            </div>
          </form>
          <div className="mt-2">
            <label className="text-xs font-medium" htmlFor="rsn">{l.reason}</label>
            <Input id="rsn" className="mt-1"
              value={form.reason ?? ""}
              onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} />
          </div>
          {error && (
            <p className="text-sm text-destructive flex items-center gap-1.5 mt-2" role="alert">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden />
              {error}
            </p>
          )}
        </CardContent>
      </Card>

      {/* My requests */}
      <h2 className="text-sm font-semibold mb-2">{l.myRequests}</h2>
      {requests.isLoading ? (
        <Skeleton className="h-32 w-full rounded-xl" />
      ) : (requests.data ?? []).length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-10 text-muted-foreground">
            <CalendarDays className="h-8 w-8" aria-hidden />
            <p className="text-sm">{l.noRequests}</p>
          </CardContent>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5 font-medium">{l.type}</th>
                  <th className="px-4 py-2.5 font-medium">{l.from}</th>
                  <th className="px-4 py-2.5 font-medium">{l.to}</th>
                  <th className="px-4 py-2.5 font-medium">{l.days}</th>
                  <th className="px-4 py-2.5 font-medium">{l.status}</th>
                  <th className="px-4 py-2.5" />
                </tr>
              </thead>
              <tbody>
                {(requests.data ?? []).map((r) => (
                  <tr key={r.id} className="border-t">
                    <td className="px-4 py-2.5">{r.leave_code}</td>
                    <td className="px-4 py-2.5">{r.start_date}</td>
                    <td className="px-4 py-2.5">{r.end_date}</td>
                    <td className="px-4 py-2.5">{r.days}</td>
                    <td className="px-4 py-2.5">
                      <Badge className={cn("font-medium", STATUS_TONE[r.status] ?? "")} variant="secondary">
                        {r.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {r.status === "pending" && (
                        <button
                          onClick={() => cancel.mutate(r.id)}
                          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-destructive"
                        >
                          <X className="h-3.5 w-3.5" aria-hidden />
                          {l.cancel}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
