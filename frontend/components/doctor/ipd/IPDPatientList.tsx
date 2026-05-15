/**
 * IPD patient list — Phase 4 inpatient overview at `/doctor/ipd`.
 *
 * Fetches every admission (`GET /api/doctor/ipd`) and renders them as a
 * card grid filtered by status (ADMITTED by default; ALL or DISCHARGED
 * via the chip strip).
 *
 * Each `IPDPatientCard` shows ward + bed + admission diagnosis + days-in
 * count and links to the admission detail page where progress notes and
 * the discharge flow live.
 *
 * Polls every 60 s so newly admitted patients appear without a manual
 * refresh. The manual refresh button is exposed for impatient users.
 */

"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BedDouble, RefreshCw } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { ipdApi, type IPDAdmission } from "@/lib/api";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { IPDPatientCard } from "./IPDPatientCard";

const FILTERS = ["ALL", "ADMITTED", "DISCHARGED"] as const;
type Filter = (typeof FILTERS)[number];

export function IPDPatientList() {
  const { t } = useI18n();
  const [filter, setFilter] = useState<Filter>("ADMITTED");

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["doctor", "ipd"],
    queryFn: ipdApi.list,
    refetchInterval: 60_000,
    staleTime: 0,
  });

  const counts = useMemo(() => {
    const list = data ?? [];
    return {
      ALL: list.length,
      ADMITTED: list.filter((a) => a.status === "ADMITTED").length,
      DISCHARGED: list.filter((a) => a.status === "DISCHARGED").length,
    };
  }, [data]);

  const visible: IPDAdmission[] = useMemo(() => {
    const list = data ?? [];
    if (filter === "ALL") return list;
    return list.filter((a) => a.status === filter);
  }, [data, filter]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <div
          role="tablist"
          aria-label="Filter IPD admissions"
          className="inline-flex rounded-full border bg-muted/40 p-1 shadow-sm"
        >
          {FILTERS.map((f) => {
            const active = filter === f;
            return (
              <button
                key={f}
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(f)}
                className={cn(
                  "px-3 sm:px-4 py-1 text-xs font-medium rounded-full whitespace-nowrap transition-all inline-flex items-center gap-1.5",
                  active
                    ? "bg-background text-emerald-700 shadow-sm border border-emerald-500/20"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {f === "ALL" ? "All" : f === "ADMITTED" ? "Admitted" : "Discharged"}
                <span
                  className={cn(
                    "tabular-nums text-[10px] rounded-full px-1.5 py-0.5",
                    active
                      ? "bg-emerald-500/10 text-emerald-700"
                      : "bg-muted text-muted-foreground"
                  )}
                >
                  {counts[f]}
                </span>
              </button>
            );
          })}
        </div>

        <div className="ml-auto">
          <Button
            variant="outline"
            size="icon"
            onClick={() => refetch()}
            disabled={isFetching}
            aria-label="Refresh"
          >
            <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </div>

      {isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : visible.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 py-16 text-muted-foreground">
          <BedDouble className="h-10 w-10 opacity-30" aria-hidden />
          <p className="text-sm">{t.doctor.ipd.empty}</p>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {visible.map((a) => (
            <IPDPatientCard key={a.id} admission={a} />
          ))}
        </div>
      )}
    </div>
  );
}
