"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { MessageSquareWarning, Clock, Mail, User, ChevronDown } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { grievanceApi, type GrievanceItem, type GrievanceStatus } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/lib/hooks/useToast";
import { formatDateTime } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
import { cn } from "@/lib/utils";

const STATUS_VARIANT: Record<GrievanceStatus, "secondary" | "warning" | "success" | "outline"> = {
  open: "secondary",
  in_progress: "warning",
  resolved: "success",
  closed: "outline",
};

function GrievanceRow({ item }: { item: GrievanceItem }) {
  const { t } = useI18n();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState(false);

  const statusMutation = useMutation({
    mutationFn: (status: GrievanceStatus) =>
      grievanceApi.updateStatus(item.id, status),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["grievances"] });
      toast({ title: "Status updated successfully." });
    },
    onError: () =>
      toast({ title: t.errors.generic, variant: "destructive" }),
  });

  return (
    <Card className={cn(
      "transition-all",
      item.status === "open" && "border-amber-200"
    )}>
      <CardContent className="p-4">
        {/* Header row */}
        <div className="flex items-start gap-3">
          <div className="h-9 w-9 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
            <MessageSquareWarning className="h-4 w-4 text-primary" aria-hidden />
          </div>

          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div className="min-w-0">
                <p className="font-semibold truncate">{item.subject}</p>
                <div className="flex flex-wrap gap-3 mt-0.5 text-xs text-muted-foreground">
                  <span className="flex items-center gap-1">
                    <User className="h-3 w-3" aria-hidden />{item.name}
                  </span>
                  <span className="flex items-center gap-1">
                    <Mail className="h-3 w-3" aria-hidden />{item.email}
                  </span>
                  <span className="flex items-center gap-1">
                    <Clock className="h-3 w-3" aria-hidden />{formatDateTime(item.created_at)}
                  </span>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <Badge variant={STATUS_VARIANT[item.status]} className="capitalize text-xs">
                  {t.grievance.status[item.status]}
                </Badge>
              </div>
            </div>

            {/* Description (expandable) */}
            <div className="mt-3">
              <p className={cn(
                "text-sm text-muted-foreground leading-relaxed",
                !expanded && "line-clamp-2"
              )}>
                {item.description}
              </p>
              {item.description.length > 120 && (
                <button
                  onClick={() => setExpanded((v) => !v)}
                  className="text-xs text-primary hover:underline mt-1 flex items-center gap-0.5"
                >
                  {expanded ? "Show less" : "Read more"}
                  <ChevronDown className={cn("h-3 w-3 transition-transform", expanded && "rotate-180")} aria-hidden />
                </button>
              )}
            </div>

            {/* Status update */}
            <div className="flex items-center gap-2 mt-3 pt-3 border-t">
              <span className="text-xs text-muted-foreground">Update status:</span>
              <Select
                value={item.status}
                onValueChange={(v) => statusMutation.mutate(v as GrievanceStatus)}
                disabled={statusMutation.isPending}
              >
                <SelectTrigger className="h-7 w-36 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(["open", "in_progress", "resolved", "closed"] as GrievanceStatus[]).map((s) => (
                    <SelectItem key={s} value={s} className="text-xs">
                      {t.grievance.status[s]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

type FilterTab = "all" | GrievanceStatus;

function AdminGrievancesInner() {
  const { t } = useI18n();
  const [filter, setFilter] = useState<FilterTab>("all");

  const { data = [], isLoading } = useQuery({
    queryKey: ["grievances"],
    queryFn: grievanceApi.list,
    refetchInterval: 60_000,
  });

  const filtered = filter === "all" ? data : data.filter((g) => g.status === filter);

  const countByStatus = (s: GrievanceStatus) => data.filter((g) => g.status === s).length;

  const TABS: { key: FilterTab; label: string }[] = [
    { key: "all", label: `All (${data.length})` },
    { key: "open", label: `Open (${countByStatus("open")})` },
    { key: "in_progress", label: `In Progress (${countByStatus("in_progress")})` },
    { key: "resolved", label: `Resolved (${countByStatus("resolved")})` },
    { key: "closed", label: `Closed (${countByStatus("closed")})` },
  ];

  return (
    <div className="space-y-6">
      <PortalHeader portal="grievance" />

      <div>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
          GRIEVANCE MANAGEMENT
        </p>
        <h1 className="text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight">{t.grievance.title}</h1>
        <p className="text-sm sm:text-base text-muted-foreground mt-3">
          Manage patient grievances and update resolution status.
        </p>
      </div>

      {/* Filter tabs */}
      <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit flex-wrap">
        {TABS.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setFilter(key)}
            className={cn(
              "px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap",
              filter === key
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground"
            )}
            aria-pressed={filter === key}
          >
            {label}
          </button>
        ))}
      </div>

      {/* List */}
      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-12 text-muted-foreground">
          <MessageSquareWarning className="h-10 w-10 mx-auto mb-3 opacity-30" aria-hidden />
          <p>No grievances found.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((item) => (
            <GrievanceRow key={item.id} item={item} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function AdminGrievancesPage() {
  return (
    <AdminGuard allow={["admin"]} portal="grievance">
      <AdminGrievancesInner />
    </AdminGuard>
  );
}
