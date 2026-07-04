"use client";

/**
 * Bed-turnover queue — dispatched whenever a bed is released to `cleaning`
 * (discharge/transfer); completing a task is what flips the bed back to
 * `vacant` (docs/ipd-portal-design.md §3.1 "Housekeeping").
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Brush } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { ipdPortalApi, type ApiError } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { StaffPageHeader, EmptyState, StatusPill, type StatusTone } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

const TASK_TONE: Record<string, StatusTone> = {
  pending: "warning",
  in_progress: "info",
  done: "positive",
};

function HousekeepingPage() {
  const { t } = useI18n();
  const h = t.ipd.housekeeping;
  const qc = useQueryClient();

  const { data: tasks, isLoading } = useQuery({
    queryKey: ["ipd", "housekeeping", "tasks"],
    queryFn: () => ipdPortalApi.housekeepingTasks(),
    refetchInterval: 15_000,
    select: (rows) => rows.filter((r) => r.status !== "done"),
  });

  const update = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      ipdPortalApi.updateHousekeepingTask(id, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ipd", "housekeeping"] }),
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={h.title} subtitle={h.subtitle} accent="fuchsia" />

      <div className="space-y-2">
        {isLoading && [0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}
        {!isLoading && (!tasks || tasks.length === 0) && <EmptyState icon={Brush} title={h.noTasks} />}
        {tasks?.map((task) => (
          <Card key={task.id}>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="text-sm font-medium">
                  {h.bed}: {task.bed_number ?? "—"}
                </p>
                <p className="text-xs text-muted-foreground">{task.ward_name ?? "—"}</p>
              </div>
              <StatusPill tone={TASK_TONE[task.status] ?? "neutral"}>
                {h.status[task.status as keyof typeof h.status] ?? task.status}
              </StatusPill>
              <div className="flex gap-2">
                {task.status === "pending" && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={update.isPending}
                    onClick={() => update.mutate({ id: task.id, status: "in_progress" })}
                  >
                    {h.start}
                  </Button>
                )}
                <Button
                  size="sm"
                  disabled={update.isPending}
                  onClick={() => update.mutate({ id: task.id, status: "done" })}
                >
                  {h.complete}
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["housekeeping", "ipd_coordinator", "admin"]} portal="ipd">
      <HousekeepingPage />
    </AdminGuard>
  );
}
