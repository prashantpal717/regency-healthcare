"use client";

/**
 * Lab audit trail viewer (L1-E).
 *
 * Paginated, auto-refreshing feed of every lab action (order create,
 * specimen collect/accession/reject, result entry, report release/reject).
 * Lives inside the `(lab)` shell, so AdminGuard is already applied.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { History, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { labApi } from "@/lib/api";
import { formatDateTime } from "@/lib/utils/format";

const PAGE_SIZE = 25;
const POLL_MS = 30_000;

export default function LabAuditPage() {
  const { t } = useI18n();
  const a = t.lab.audit;
  const [page, setPage] = useState(1);

  const audit = useQuery({
    queryKey: ["lab", "audit", page],
    queryFn: () => labApi.audit({ page, size: PAGE_SIZE }),
    refetchInterval: POLL_MS,
  });

  const total = audit.data?.total ?? 0;
  const maxPage = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-foreground">{a.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{a.subtitle}</p>
        </div>
        <Button variant="outline" size="sm" onClick={() => audit.refetch()}>
          <RefreshCw className="h-4 w-4 mr-1.5" aria-hidden />
          {a.refresh}
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <History className="h-4 w-4 text-teal-600" aria-hidden />
            {a.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {audit.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-10 w-full" />
              ))}
            </div>
          ) : !audit.data || audit.data.rows.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{a.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{a.time}</th>
                    <th className="py-2 pr-3 font-medium">{a.action}</th>
                    <th className="py-2 pr-3 font-medium">{a.entity}</th>
                    <th className="py-2 pr-3 font-medium">{a.user}</th>
                    <th className="py-2 font-medium">{a.details}</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.data.rows.map((r) => (
                    <tr key={r.id} className="border-b last:border-0 align-top">
                      <td className="py-2 pr-3 text-xs text-muted-foreground whitespace-nowrap">
                        {formatDateTime(r.timestamp)}
                      </td>
                      <td className="py-2 pr-3">
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {r.action}
                        </Badge>
                      </td>
                      <td className="py-2 pr-3 text-xs">
                        <span className="text-muted-foreground">{r.resource_type}</span>
                        {r.resource_id && (
                          <span className="block font-mono text-[10px] text-muted-foreground/70">
                            {r.resource_id.slice(0, 8)}…
                          </span>
                        )}
                      </td>
                      <td className="py-2 pr-3 text-xs text-muted-foreground">
                        {r.user_email ?? "—"}
                      </td>
                      <td className="py-2 text-[11px] font-mono text-muted-foreground max-w-xs truncate">
                        {Object.keys(r.metadata).length > 0 ? JSON.stringify(r.metadata) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Pagination */}
          {total > PAGE_SIZE && (
            <div className="flex items-center justify-between pt-4 text-sm">
              <span className="text-muted-foreground">
                {a.page} {page} / {maxPage}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="h-4 w-4 mr-1" aria-hidden />
                  {a.prev}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= maxPage}
                  onClick={() => setPage((p) => p + 1)}
                >
                  {a.next}
                  <ChevronRight className="h-4 w-4 ml-1" aria-hidden />
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
