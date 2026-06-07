"use client";

/**
 * HR Leave Approvals — /hr/leave (HR programme S2).
 *
 * Gated to hr_manager / admin. Lists pending leave requests with approve /
 * reject actions; approval deducts the employee's balance server-side.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, X, CalendarCheck, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hrApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function LeaveQueueInner() {
  const { t, isHindi } = useI18n();
  const l = t.leave;
  const qc = useQueryClient();
  const [actingId, setActingId] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["hr", "leave", "queue"],
    queryFn: () => hrApi.leaveQueue("pending"),
  });

  const decide = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "approve" | "reject" }) =>
      hrApi.decideLeave(id, action),
    onMutate: ({ id }) => setActingId(id),
    onSettled: () => {
      setActingId(null);
      qc.invalidateQueries({ queryKey: ["hr", "leave", "queue"] });
    },
  });

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {t.hr.back}
      </Link>

      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{l.queueTitle}</h1>
        <p className="text-sm text-muted-foreground mt-1">{l.queueSubtitle}</p>
      </div>

      {isLoading ? (
        <Skeleton className="h-48 w-full rounded-xl" />
      ) : !data || data.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <CalendarCheck className="h-8 w-8" aria-hidden />
            <p className="text-sm">{l.noPending}</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {data.map((r) => {
            const busy = actingId === r.id && decide.isPending;
            return (
              <Card key={r.id}>
                <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div className="min-w-0">
                    <p className="font-medium">{r.employee_name ?? r.employee_id}</p>
                    <p className="text-xs text-muted-foreground">
                      {r.leave_code} · {r.start_date} → {r.end_date} · {r.days} {l.days.toLowerCase()}
                    </p>
                    {r.reason && <p className="text-xs text-muted-foreground mt-0.5 italic">“{r.reason}”</p>}
                  </div>
                  <div className="flex gap-2 shrink-0">
                    <Button
                      size="sm"
                      onClick={() => decide.mutate({ id: r.id, action: "approve" })}
                      disabled={busy}
                    >
                      {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
                      {l.approve}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => decide.mutate({ id: r.id, action: "reject" })}
                      disabled={busy}
                    >
                      <X className="h-4 w-4 mr-1" aria-hidden />
                      {l.reject}
                    </Button>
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

export default function HRLeaveQueuePage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <LeaveQueueInner />
    </AdminGuard>
  );
}
