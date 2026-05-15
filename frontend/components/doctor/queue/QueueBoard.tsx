/**
 * OPD queue board — the Phase 1 orchestrator for `/doctor/queue`.
 *
 * Responsibilities
 * ----------------
 * - Fetches today's queue (`GET /api/doctor/queue`) and refreshes every 30s.
 * - Renders a status-filter chip strip (ALL / WAITING / ARRIVED / IN_CONSULT
 *   / DONE / NO_SHOW) with per-status counts.
 * - Lays out patient cards in a responsive grid (1 col mobile → 3 col xl).
 * - Owns the optimistic-update mutation for `PATCH /queue/{id}/status` so
 *   status pills flip immediately while the request is in flight.
 * - Hosts the "Emergency Patient" insertion modal at the top-right.
 *
 * The card itself (`QueuePatientCard`) handles per-patient rendering;
 * `StatusDropdown` owns the inline status select; `EmergencyInsertModal`
 * handles the priority-override dialog. This component is purely the
 * filter + grid + mutation glue.
 */

"use client";

import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Siren, RefreshCw, Inbox } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorApi, type QueueAppointment, type QueueStatus, type DoctorQueue } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { QueuePatientCard } from "./QueuePatientCard";
import { EmergencyInsertModal } from "./EmergencyInsertModal";

const REFETCH_MS = 30_000;

const FILTER_TABS: ("ALL" | QueueStatus)[] = [
  "ALL",
  "WAITING",
  "ARRIVED",
  "IN_CONSULT",
  "DONE",
  "NO_SHOW",
];

export function QueueBoard() {
  const { t } = useI18n();
  const qc = useQueryClient();

  const [filter, setFilter] = useState<"ALL" | QueueStatus>("ALL");
  const [emergencyOpen, setEmergencyOpen] = useState(false);
  const [pendingId, setPendingId] = useState<string | null>(null);

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["doctor", "queue"],
    queryFn: doctorApi.queue,
    refetchInterval: REFETCH_MS,
    staleTime: 0,
  });

  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: QueueStatus }) =>
      doctorApi.updateStatus(id, status),
    onMutate: async ({ id, status }) => {
      setPendingId(id);
      // Optimistic update
      await qc.cancelQueries({ queryKey: ["doctor", "queue"] });
      const previous = qc.getQueryData<DoctorQueue>(["doctor", "queue"]);
      if (previous) {
        qc.setQueryData<DoctorQueue>(["doctor", "queue"], {
          ...previous,
          appointments: previous.appointments.map((a) =>
            a.id === id ? { ...a, status } : a
          ),
        });
      }
      return { previous };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.previous) qc.setQueryData(["doctor", "queue"], ctx.previous);
    },
    onSettled: () => {
      setPendingId(null);
      qc.invalidateQueries({ queryKey: ["doctor", "queue"] });
    },
  });

  const appointments = data?.appointments ?? [];
  const showLoading = isLoading || !data;

  const counts = useMemo(() => {
    const c: Record<"ALL" | QueueStatus, number> = {
      ALL: appointments.length,
      WAITING: 0, ARRIVED: 0, IN_CONSULT: 0, DONE: 0, NO_SHOW: 0,
    };
    for (const a of appointments) c[a.status] += 1;
    return c;
  }, [appointments]);

  const visible: QueueAppointment[] = useMemo(() => {
    if (filter === "ALL") return appointments;
    return appointments.filter((a) => a.status === filter);
  }, [appointments, filter]);

  function handleStatusChange(id: string, status: QueueStatus) {
    statusMutation.mutate({ id, status });
  }

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-3">
        <div
          role="tablist"
          aria-label="Filter queue by status"
          className="inline-flex rounded-full border bg-muted/40 p-1 shadow-sm overflow-x-auto max-w-full"
        >
          {FILTER_TABS.map((tab) => {
            const active = filter === tab;
            const label = tab === "ALL" ? t.doctor.queue.filterAll : t.doctor.queue.filters[tab];
            return (
              <button
                key={tab}
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(tab)}
                className={cn(
                  "px-3 sm:px-4 py-1 text-xs font-medium rounded-full whitespace-nowrap transition-all inline-flex items-center gap-1.5",
                  active
                    ? "bg-background text-emerald-700 shadow-sm border border-emerald-500/20"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {label}
                <span
                  className={cn(
                    "tabular-nums text-[10px] rounded-full px-1.5 py-0.5",
                    active ? "bg-emerald-500/10 text-emerald-700" : "bg-muted text-muted-foreground"
                  )}
                >
                  {counts[tab]}
                </span>
              </button>
            );
          })}
        </div>

        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="outline"
            size="icon"
            onClick={() => refetch()}
            disabled={isFetching}
            aria-label="Refresh queue"
          >
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
          <Button
            onClick={() => setEmergencyOpen(true)}
            className="bg-rose-600 hover:bg-rose-700"
          >
            <Siren className="h-4 w-4 mr-1.5" aria-hidden />
            {t.doctor.queue.addEmergency}
          </Button>
        </div>
      </div>

      {/* Grid */}
      {showLoading ? (
        <div className="grid gap-3 sm:gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : visible.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 py-16 text-muted-foreground">
          <Inbox className="h-10 w-10 opacity-30" aria-hidden />
          <p className="text-sm">{t.doctor.queue.empty}</p>
        </div>
      ) : (
        <div
          className="grid gap-3 sm:gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3"
          role="list"
          aria-label={t.doctor.queue.title}
        >
          {visible.map((a) => (
            <div key={a.id} role="listitem">
              <QueuePatientCard
                appointment={a}
                onChangeStatus={handleStatusChange}
                isUpdating={pendingId === a.id}
              />
            </div>
          ))}
        </div>
      )}

      <EmergencyInsertModal open={emergencyOpen} onOpenChange={setEmergencyOpen} />
    </div>
  );
}
