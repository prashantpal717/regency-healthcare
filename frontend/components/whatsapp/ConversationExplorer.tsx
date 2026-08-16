"use client";

/**
 * Conversations tab — server-filtered table plus the thread drill-down dialog.
 *
 * Why a hand-rolled table instead of `components/analytics/DataTable`
 * -------------------------------------------------------------------
 * `DataTable` paginates, searches and sorts *client-side* over rows it already
 * holds. This list is server-paginated and server-filtered (the archive is
 * unbounded and holds patient message metadata, so shipping it all to the
 * browser is neither fast nor appropriate). Using `DataTable` here would mean
 * two competing pagination models fighting over the same rows.
 *
 * PII: rows render `wa_id_masked` only. The unmasked number exists solely in
 * the drill-down payload, and fetching it writes a server-side audit row
 * naming the reader — which is why the dialog fetches on open rather than
 * prefetching every row.
 */

import * as React from "react";
import { Download, Eye, MessageSquare, ChevronLeft, ChevronRight } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppConversations } from "@/lib/hooks/useWhatsAppAnalytics";
import { whatsappAnalyticsApi, type WaConversationFilters } from "@/lib/api";
import { cn } from "@/lib/utils";

import { ConversationThread } from "./ConversationThread";
import {
  PanelEmpty, PanelError, PanelLoading, ResolutionBadge, SentimentBadge,
  formatDateTime, formatDuration,
} from "./shared";

const ALL = "__all__";

export function ConversationExplorer({ windowDays }: { windowDays: number }) {
  const { t, isHindi } = useI18n();
  const c = t.whatsappCentre;
  const locale = isHindi ? "hi-IN" : "en-IN";

  const [page, setPage] = React.useState(1);
  const [phone, setPhone] = React.useState("");
  const [sentiment, setSentiment] = React.useState(ALL);
  const [resolution, setResolution] = React.useState(ALL);
  const [escalatedOnly, setEscalatedOnly] = React.useState(false);
  const [openId, setOpenId] = React.useState<string | null>(null);

  // Debounce the suffix search so a 4-keystroke entry is one request, not four.
  const [debouncedPhone, setDebouncedPhone] = React.useState("");
  React.useEffect(() => {
    const id = setTimeout(() => setDebouncedPhone(phone.trim()), 350);
    return () => clearTimeout(id);
  }, [phone]);

  // Any filter change invalidates the current page number — staying on page 4
  // of a freshly-narrowed result set shows an empty table that looks like a bug.
  React.useEffect(() => {
    setPage(1);
  }, [debouncedPhone, sentiment, resolution, escalatedOnly, windowDays]);

  const filters: WaConversationFilters = React.useMemo(() => {
    const since = new Date();
    since.setDate(since.getDate() - windowDays);
    return {
      page,
      pageSize: 25,
      dateFrom: since.toISOString(),
      phone: debouncedPhone || undefined,
      sentiment: sentiment === ALL ? undefined : sentiment,
      resolution: resolution === ALL ? undefined : resolution,
      escalated: escalatedOnly ? true : undefined,
    };
  }, [page, windowDays, debouncedPhone, sentiment, resolution, escalatedOnly]);

  const { data, isLoading, isError } = useWhatsAppConversations(filters);

  const onExport = async () => {
    const csv = await whatsappAnalyticsApi.exportCsv(windowDays);
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `whatsapp-conversations-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-4">
      {/* Filters */}
      <Card className="flex flex-wrap items-center gap-3 p-3">
        <Input
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder={c.conversations.search}
          className="h-9 w-[180px]"
          inputMode="numeric"
          maxLength={8}
        />
        <Select value={sentiment} onValueChange={setSentiment}>
          <SelectTrigger className="h-9 w-[150px]">
            <SelectValue placeholder={c.conversations.filterSentiment} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{c.conversations.allSentiments}</SelectItem>
            <SelectItem value="positive">positive</SelectItem>
            <SelectItem value="neutral">neutral</SelectItem>
            <SelectItem value="negative">negative</SelectItem>
            <SelectItem value="frustrated">frustrated</SelectItem>
          </SelectContent>
        </Select>
        <Select value={resolution} onValueChange={setResolution}>
          <SelectTrigger className="h-9 w-[150px]">
            <SelectValue placeholder={c.conversations.filterResolution} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{c.conversations.allResolutions}</SelectItem>
            <SelectItem value="resolved">resolved</SelectItem>
            <SelectItem value="escalated">escalated</SelectItem>
            <SelectItem value="abandoned">abandoned</SelectItem>
            <SelectItem value="unknown">unknown</SelectItem>
          </SelectContent>
        </Select>
        <Button
          variant={escalatedOnly ? "default" : "outline"}
          size="sm"
          onClick={() => setEscalatedOnly((v) => !v)}
        >
          {c.conversations.escalatedOnly}
        </Button>
        <div className="ml-auto flex items-center gap-2">
          <span className="hidden text-[11px] text-muted-foreground sm:inline">
            {c.conversations.exportHint}
          </span>
          <Button variant="outline" size="sm" onClick={onExport}>
            <Download className="mr-1.5 h-4 w-4" aria-hidden />
            {c.conversations.export}
          </Button>
        </div>
      </Card>

      {/* Table */}
      <Card className="overflow-hidden">
        {isLoading ? (
          <PanelLoading label={c.common.loading} />
        ) : isError || !data ? (
          <PanelError label={c.common.error} />
        ) : data.items.length === 0 ? (
          <PanelEmpty label={c.conversations.empty} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 border-b bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 text-left font-medium">{c.conversations.colContact}</th>
                  <th className="px-4 py-3 text-left font-medium">{c.conversations.colStarted}</th>
                  <th className="px-4 py-3 text-right font-medium">{c.conversations.colMessages}</th>
                  <th className="px-4 py-3 text-right font-medium">{c.conversations.colTurns}</th>
                  <th className="px-4 py-3 text-left font-medium">{c.conversations.colSentiment}</th>
                  <th className="px-4 py-3 text-left font-medium">{c.conversations.colIntent}</th>
                  <th className="px-4 py-3 text-left font-medium">{c.conversations.colResolution}</th>
                  <th className="px-4 py-3 text-right font-medium">{c.conversations.colCost}</th>
                  <th className="px-4 py-3" />
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr
                    key={row.id}
                    className={cn(
                      "border-b transition-colors last:border-0 hover:bg-muted/40",
                      row.escalated && "bg-amber-50/60 dark:bg-amber-950/20",
                    )}
                  >
                    <td className="px-4 py-3">
                      <div className="font-medium tabular-nums">{row.wa_id_masked}</div>
                      {row.display_name && (
                        <div className="text-xs text-muted-foreground">{row.display_name}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">
                      <div>{formatDateTime(row.started_at, locale)}</div>
                      <div className="text-xs">{formatDuration(row.duration_seconds)}</div>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.message_count}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.turn_count}</td>
                    <td className="px-4 py-3">
                      <SentimentBadge sentiment={row.sentiment} />
                    </td>
                    <td className="px-4 py-3">
                      {row.primary_intent ? (
                        <Badge variant="outline">{row.primary_intent}</Badge>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <ResolutionBadge resolution={row.resolution} />
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-muted-foreground">
                      ₹{row.est_cost_inr.toFixed(2)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setOpenId(row.id)}
                        aria-label={c.conversations.viewThread}
                      >
                        <Eye className="h-4 w-4" aria-hidden />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {data && data.total > 0 && (
          <div className="flex items-center justify-between border-t px-4 py-3 text-sm">
            <span className="text-muted-foreground">
              {c.conversations.pageOf
                .replace("{page}", String(data.page))
                .replace("{pages}", String(pages))}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={data.page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="mr-1 h-4 w-4" aria-hidden />
                {c.conversations.prev}
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={data.page >= pages}
                onClick={() => setPage((p) => p + 1)}
              >
                {c.conversations.next}
                <ChevronRight className="ml-1 h-4 w-4" aria-hidden />
              </Button>
            </div>
          </div>
        )}
      </Card>

      <p className="flex items-center justify-center gap-1.5 text-[11px] text-muted-foreground">
        <MessageSquare className="h-3 w-3" aria-hidden />
        {c.thread.revealNote}
      </p>

      <ConversationThread id={openId} onClose={() => setOpenId(null)} />
    </div>
  );
}
