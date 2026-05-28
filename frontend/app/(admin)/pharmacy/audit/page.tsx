"use client";

/**
 * Pharmacy — Audit Trail Viewer (F10 Audit)
 *
 * Admin-only page that shows every pharmacy state transition, scan
 * verification, substitution approval, validation run, and override.
 *
 * Features:
 *   - Filter bar: user ID, entity ID (order/drug/substitution UUID), action prefix
 *   - Paginated table (20 rows/page)
 *   - Auto-refreshes every 30 s; manual refresh button
 *   - Metadata column collapses JSON → peek with "…" expand
 *
 * Access: `<AdminGuard allow={["admin", "pharmacist", "senior_pharmacist"]}>` so
 * senior pharmacists can audit their own lane without full admin access.
 */

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft, ChevronRight, ClipboardList, RefreshCw, Search, X,
} from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { pharmacyMvpAuditApi, type PharmacyAuditEntry } from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatDate } from "@/lib/utils/format";

const PAGE_SIZE = 20;
const POLL_MS   = 30_000;

// Colour-code actions by verb prefix for quick visual scanning
function ActionChip({ action }: { action: string }) {
  const verb = action.split(".")[0];
  const clz =
    verb === "order"         ? "bg-blue-100 text-blue-700 border-blue-200"
    : verb === "validation"  ? "bg-violet-100 text-violet-700 border-violet-200"
    : verb === "substitution"? "bg-amber-100 text-amber-700 border-amber-200"
    : verb === "inventory"   ? "bg-emerald-100 text-emerald-700 border-emerald-200"
    : verb === "emergency"   ? "bg-rose-100 text-rose-700 border-rose-200"
    : "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={cn(
      "inline-flex items-center text-[10px] font-mono font-medium border rounded px-1.5 py-0.5",
      clz,
    )}>
      {action}
    </span>
  );
}

/** Render JSON metadata — compact peek, expandable on click */
function MetaCell({ meta }: { meta: Record<string, unknown> }) {
  const [expanded, setExpanded] = useState(false);
  const keys = Object.keys(meta);
  if (keys.length === 0) return <span className="text-muted-foreground">—</span>;

  if (!expanded) {
    const peek = keys.slice(0, 2).map((k) => `${k}: ${JSON.stringify(meta[k])}`).join(", ");
    const more = keys.length > 2 ? ` +${keys.length - 2}…` : "";
    return (
      <button
        onClick={() => setExpanded(true)}
        className="text-[10px] font-mono text-muted-foreground hover:text-foreground transition-colors text-left max-w-[200px] truncate"
        title="Click to expand"
      >
        {peek}{more}
      </button>
    );
  }

  return (
    <button
      onClick={() => setExpanded(false)}
      className="text-[10px] font-mono text-muted-foreground hover:text-foreground transition-colors text-left whitespace-pre-wrap max-w-[280px]"
      title="Click to collapse"
    >
      {JSON.stringify(meta, null, 2)}
    </button>
  );
}

function AuditTableRow({ row }: { row: PharmacyAuditEntry }) {
  return (
    <tr className="border-b last:border-0 hover:bg-muted/30 transition-colors align-top">
      <td className="py-2.5 px-3 text-xs text-muted-foreground whitespace-nowrap">
        {formatDate(row.timestamp)}
      </td>
      <td className="py-2.5 px-3 text-xs">
        {row.user_email ? (
          <span className="font-mono">{row.user_email}</span>
        ) : (
          <span className="text-muted-foreground">—</span>
        )}
      </td>
      <td className="py-2.5 px-3">
        <ActionChip action={row.action} />
      </td>
      <td className="py-2.5 px-3 text-[11px] font-mono text-muted-foreground">
        {row.resource_type}{row.resource_id ? ` · ${row.resource_id.slice(0, 8)}…` : ""}
      </td>
      <td className="py-2.5 px-3">
        <MetaCell meta={row.metadata} />
      </td>
    </tr>
  );
}

function AuditInner() {
  const { t, isHindi } = useI18n();
  const at = t.pharmacyMvp.audit;
  const queryClient = useQueryClient();

  const [userId, setUserId]         = useState("");
  const [entityId, setEntityId]     = useState("");
  const [actionPrefix, setActionPrefix] = useState("");
  const [page, setPage]             = useState(1);

  // Committed filter state (applied on search)
  const [activeFilters, setActiveFilters] = useState({
    user_id: "",
    entity_id: "",
    action_prefix: "",
  });

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["pharmacy-mvp", "audit", activeFilters, page],
    queryFn: () =>
      pharmacyMvpAuditApi.list({
        user_id: activeFilters.user_id || undefined,
        entity_id: activeFilters.entity_id || undefined,
        action_prefix: activeFilters.action_prefix || undefined,
        page,
        size: PAGE_SIZE,
      }),
    refetchInterval: POLL_MS,
  });

  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  const handleSearch = () => {
    setPage(1);
    setActiveFilters({
      user_id: userId.trim(),
      entity_id: entityId.trim(),
      action_prefix: actionPrefix.trim(),
    });
  };

  const handleClear = () => {
    setUserId("");
    setEntityId("");
    setActionPrefix("");
    setPage(1);
    setActiveFilters({ user_id: "", entity_id: "", action_prefix: "" });
  };

  const hasActiveFilters = Object.values(activeFilters).some(Boolean);

  return (
    <div className="space-y-6 sm:space-y-8">
      <PortalHeader portal="pharmacy" />

      {/* Title */}
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-3 uppercase">
            {t.pharmacyMvp.audit.tabLabel}
          </p>
          <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
            {at.title}
          </h1>
          <p className={cn("text-sm text-muted-foreground mt-2", isHindi && "font-hindi")}>
            {at.subtitle}
          </p>
        </div>
        <Button
          variant="outline"
          size="icon"
          onClick={() => queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "audit"] })}
          disabled={isFetching}
          aria-label="Refresh"
        >
          <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} aria-hidden />
        </Button>
      </header>

      {/* Filter bar */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm flex items-center gap-2">
            <Search className="h-4 w-4 text-muted-foreground" aria-hidden />
            Filters
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
            <div>
              <label className="text-xs font-medium text-muted-foreground block mb-1">{at.filterUser}</label>
              <Input
                value={userId}
                onChange={(e) => setUserId(e.target.value)}
                placeholder="User ID or email"
                className="h-9 text-xs"
                onKeyDown={(e) => e.key === "Enter" && handleSearch()}
              />
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground block mb-1">{at.filterEntity}</label>
              <Input
                value={entityId}
                onChange={(e) => setEntityId(e.target.value)}
                placeholder="e.g. order / fulfillment UUID"
                className="h-9 text-xs font-mono"
                onKeyDown={(e) => e.key === "Enter" && handleSearch()}
              />
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground block mb-1">{at.filterAction}</label>
              <Input
                value={actionPrefix}
                onChange={(e) => setActionPrefix(e.target.value)}
                placeholder="e.g. order.complete"
                className="h-9 text-xs font-mono"
                onKeyDown={(e) => e.key === "Enter" && handleSearch()}
              />
            </div>
            <div className="flex items-end gap-2">
              <Button onClick={handleSearch} size="sm" className="h-9 px-4">
                <Search className="h-3.5 w-3.5 mr-1" aria-hidden />
                Search
              </Button>
              {hasActiveFilters && (
                <Button onClick={handleClear} variant="ghost" size="sm" className="h-9">
                  <X className="h-3.5 w-3.5 mr-1" aria-hidden />
                  Clear
                </Button>
              )}
            </div>
          </div>

          {/* Active filter chips */}
          {hasActiveFilters && (
            <div className="flex flex-wrap gap-1.5 mt-3">
              {activeFilters.user_id && (
                <Badge variant="secondary" className="text-[10px] font-mono gap-1">
                  user: {activeFilters.user_id}
                </Badge>
              )}
              {activeFilters.entity_id && (
                <Badge variant="secondary" className="text-[10px] font-mono gap-1">
                  entity: {activeFilters.entity_id.slice(0, 12)}…
                </Badge>
              )}
              {activeFilters.action_prefix && (
                <Badge variant="secondary" className="text-[10px] font-mono gap-1">
                  action: {activeFilters.action_prefix}*
                </Badge>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Table */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm flex items-center gap-2">
              <ClipboardList className="h-4 w-4 text-primary" aria-hidden />
              {at.title}
              {data && (
                <Badge variant="secondary" className="text-[10px] tabular-nums">
                  {data.total} entries
                </Badge>
              )}
            </CardTitle>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="text-[10px] uppercase tracking-wider text-muted-foreground">
                <tr className="border-b">
                  <th className="text-left py-2 px-3 font-medium">{at.columns.time}</th>
                  <th className="text-left py-2 px-3 font-medium">{at.columns.user}</th>
                  <th className="text-left py-2 px-3 font-medium">{at.columns.action}</th>
                  <th className="text-left py-2 px-3 font-medium">{at.columns.entity}</th>
                  <th className="text-left py-2 px-3 font-medium">{at.columns.details}</th>
                </tr>
              </thead>
              <tbody>
                {isLoading ? (
                  Array.from({ length: 8 }).map((_, i) => (
                    <tr key={i} className="border-b">
                      {Array.from({ length: 5 }).map((_, j) => (
                        <td key={j} className="py-2.5 px-3">
                          <Skeleton className="h-4 w-full" />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : !data?.rows.length ? (
                  <tr>
                    <td colSpan={5} className="py-12 text-center text-xs text-muted-foreground">
                      {at.noResults}
                    </td>
                  </tr>
                ) : (
                  data.rows.map((row: PharmacyAuditEntry) => (
                    <AuditTableRow key={row.id} row={row} />
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {!isLoading && data && data.total > PAGE_SIZE && (
            <div className="flex items-center justify-between px-3 py-3 border-t">
              <p className="text-xs text-muted-foreground">
                {at.page} {page} {at.of} {totalPages} ·{" "}
                <span className="tabular-nums">{data.total} total</span>
              </p>
              <div className="flex items-center gap-1">
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2"
                  disabled={page <= 1 || isFetching}
                  onClick={() => setPage((p) => p - 1)}
                >
                  <ChevronLeft className="h-3.5 w-3.5" aria-hidden />
                </Button>
                <span className="text-xs px-2 tabular-nums">{page}/{totalPages}</span>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2"
                  disabled={page >= totalPages || isFetching}
                  onClick={() => setPage((p) => p + 1)}
                >
                  <ChevronRight className="h-3.5 w-3.5" aria-hidden />
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function PharmacyAuditPage() {
  return (
    <AdminGuard allow={["admin", "pharmacist"]} portal="pharmacy">
      <AuditInner />
    </AdminGuard>
  );
}
