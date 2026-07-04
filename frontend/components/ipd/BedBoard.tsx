"use client";

/**
 * Live ward/bed board — the "one bed board, many lenses" primitive (per
 * docs/ipd-portal-design.md §3.1). Shared by the IPD portal's own Bed
 * Board page, the admit/transfer wizard's bed picker, and Front Desk's
 * read-only availability view.
 */

import { useQuery } from "@tanstack/react-query";
import { BedDouble } from "lucide-react";

import { ipdPortalApi, type IpdBed } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { EmptyState, StatusPill, type StatusTone } from "@/components/staff/kit";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const STATUS_TONE: Record<string, StatusTone> = {
  vacant: "positive",
  occupied: "info",
  cleaning: "warning",
  blocked: "critical",
};

interface BedBoardProps {
  hospitalId?: string;
  /** When provided, beds become clickable and only these statuses are selectable. */
  onSelectBed?: (bed: IpdBed, wardName: string) => void;
  selectableStatuses?: string[];
  selectedBedId?: string;
  className?: string;
}

export function BedBoard({
  hospitalId,
  onSelectBed,
  selectableStatuses,
  selectedBedId,
  className,
}: BedBoardProps) {
  const { t } = useI18n();
  const b = t.ipd.beds;

  const { data: board, isLoading } = useQuery({
    queryKey: ["ipd", "bed-board", hospitalId],
    queryFn: () => ipdPortalApi.bedBoard(hospitalId),
    refetchInterval: 30_000,
  });

  if (isLoading) {
    return (
      <div className={cn("space-y-4", className)}>
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-28 w-full" />
        ))}
      </div>
    );
  }

  if (!board || board.length === 0) {
    return <EmptyState icon={BedDouble} title={b.noBeds} className={className} />;
  }

  return (
    <div className={cn("space-y-4", className)}>
      {board.map(({ ward, beds }) => (
        <div key={ward.id} className="rounded-lg border bg-card p-4">
          <div className="mb-3 flex items-baseline justify-between gap-2">
            <h3 className="text-sm font-semibold">
              {ward.name_en}{" "}
              <span className="font-normal text-muted-foreground">({ward.code})</span>
            </h3>
            <span className="text-xs tabular-nums text-muted-foreground">
              {ward.occupied_beds}/{ward.total_beds} {b.status.occupied.toLowerCase()}
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {beds.map((bed) => {
              const selectable =
                !!onSelectBed && (!selectableStatuses || selectableStatuses.includes(bed.status));
              return (
                <button
                  key={bed.id}
                  type="button"
                  disabled={!selectable}
                  onClick={() => selectable && onSelectBed?.(bed, ward.name_en)}
                  className={cn(
                    "flex min-w-[92px] flex-col gap-1 rounded-md border px-3 py-2 text-left text-xs transition-colors",
                    selectable && "cursor-pointer hover:border-fuchsia-400 hover:bg-fuchsia-50",
                    !selectable && onSelectBed && "cursor-not-allowed opacity-50",
                    selectedBedId === bed.id && "border-fuchsia-500 bg-fuchsia-50 ring-1 ring-fuchsia-500",
                  )}
                >
                  <span className="font-medium">{bed.bed_number}</span>
                  <StatusPill tone={STATUS_TONE[bed.status] ?? "neutral"}>
                    {b.status[bed.status as keyof typeof b.status] ?? bed.status}
                  </StatusPill>
                  {bed.bed_class && (
                    <span className="text-muted-foreground">
                      {b.bedClass[bed.bed_class as keyof typeof b.bedClass] ?? bed.bed_class}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
