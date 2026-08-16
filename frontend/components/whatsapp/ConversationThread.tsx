"use client";

/**
 * Thread drill-down dialog — the conversation as the patient experienced it.
 *
 * Renders inbound/outbound bubbles with Meta delivery state, per-message
 * sentiment, fallback markers, and the derived summary/flags.
 *
 * This is the only surface in the portal that shows an unmasked phone number
 * and raw message text, and the server writes an audit row naming the reader
 * on every fetch. That is why it mounts on demand (no prefetch) and does not
 * poll — a background refetch would fabricate access events for a dialog
 * nobody is looking at.
 */

import { AlertTriangle, Ban, Bot, CheckCheck, Check, Clock, User, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Sparkline } from "@/components/analytics/charts";
import { useI18n } from "@/lib/hooks/useI18n";
import { useWhatsAppConversation } from "@/lib/hooks/useWhatsAppAnalytics";
import { cn } from "@/lib/utils";
import type { WaMessage } from "@/lib/api";

import {
  PanelError, PanelLoading, ResolutionBadge, SentimentBadge, formatDuration, formatTime,
} from "./shared";

/** Meta delivery state → icon. Mirrors WhatsApp's own tick vocabulary. */
function DeliveryTicks({ status }: { status: string }) {
  switch (status) {
    case "read":
      return <CheckCheck className="h-3.5 w-3.5 text-sky-500" aria-hidden />;
    case "delivered":
      return <CheckCheck className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />;
    case "sent":
      return <Check className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />;
    case "failed":
      return <XCircle className="h-3.5 w-3.5 text-destructive" aria-hidden />;
    default:
      return <Clock className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />;
  }
}

function Bubble({ message, locale }: { message: WaMessage; locale: string }) {
  const { t } = useI18n();
  const c = t.whatsappCentre;
  const inbound = message.direction === "inbound";

  return (
    <div className={cn("flex gap-2", inbound ? "justify-start" : "justify-end")}>
      {inbound && (
        <div className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-muted">
          <User className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
        </div>
      )}
      <div className={cn("max-w-[75%] space-y-1", !inbound && "items-end text-right")}>
        <div
          className={cn(
            "rounded-2xl px-3.5 py-2 text-sm",
            inbound
              ? "rounded-tl-sm bg-muted text-foreground"
              : "rounded-tr-sm bg-emerald-600 text-white dark:bg-emerald-700",
          )}
        >
          {message.body_text || (
            <span className="italic opacity-70">
              {message.template_name ? `[${message.template_name}]` : message.message_type}
            </span>
          )}
        </div>
        <div
          className={cn(
            "flex flex-wrap items-center gap-1.5 text-[10px] text-muted-foreground",
            !inbound && "justify-end",
          )}
        >
          <span className="tabular-nums">{formatTime(message.created_at, locale)}</span>
          {!inbound && <DeliveryTicks status={message.status} />}
          {inbound && message.sentiment && message.sentiment !== "neutral" && (
            <SentimentBadge sentiment={message.sentiment} />
          )}
          {message.is_fallback && (
            <Badge variant="warning" className="gap-1 px-1.5 py-0 text-[10px]">
              <Ban className="h-2.5 w-2.5" aria-hidden />
              {c.thread.fallback}
            </Badge>
          )}
          {message.escalation_requested && (
            <Badge variant="destructive" className="gap-1 px-1.5 py-0 text-[10px]">
              <AlertTriangle className="h-2.5 w-2.5" aria-hidden />
              {c.thread.escalation}
            </Badge>
          )}
          {message.llm_latency_ms !== null && (
            <span className="tabular-nums opacity-70">{message.llm_latency_ms}ms</span>
          )}
        </div>
      </div>
      {!inbound && (
        <div className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-100 dark:bg-emerald-900">
          <Bot className="h-3.5 w-3.5 text-emerald-700 dark:text-emerald-300" aria-hidden />
        </div>
      )}
    </div>
  );
}

export function ConversationThread({
  id,
  onClose,
}: {
  id: string | null;
  onClose: () => void;
}) {
  const { t, isHindi } = useI18n();
  const c = t.whatsappCentre;
  const locale = isHindi ? "hi-IN" : "en-IN";
  const { data, isLoading, isError } = useWhatsAppConversation(id);

  return (
    <Dialog open={!!id} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[85vh] max-w-3xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {c.thread.title}
            {data && <SentimentBadge sentiment={data.conversation.sentiment} />}
            {data && <ResolutionBadge resolution={data.conversation.resolution} />}
          </DialogTitle>
          <DialogDescription>
            {data
              ? `${c.thread.contact}: ${data.wa_id} · ${data.conversation.message_count} · ${formatDuration(
                  data.conversation.duration_seconds,
                )}`
              : c.common.loading}
          </DialogDescription>
        </DialogHeader>

        {isLoading ? (
          <PanelLoading label={c.common.loading} />
        ) : isError || !data ? (
          <PanelError label={c.common.error} />
        ) : (
          <div className="space-y-5">
            {/* Derived intelligence */}
            {(data.summary || data.unresolved_query || data.flags.length > 0) && (
              <div className="space-y-2 rounded-xl border bg-muted/30 p-4 text-sm">
                {data.summary && (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {c.thread.summary}
                    </p>
                    <p className="mt-0.5">{data.summary}</p>
                  </div>
                )}
                {data.unresolved_query && (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {c.thread.unresolved}
                    </p>
                    <p className="mt-0.5 italic">{data.unresolved_query}</p>
                  </div>
                )}
                {data.flags.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {c.thread.flags}
                    </span>
                    {data.flags.map((f) => (
                      <Badge key={f} variant="outline" className="text-[10px]">
                        {f}
                      </Badge>
                    ))}
                  </div>
                )}
                {data.sentiment_trajectory.length > 1 && (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {c.thread.trajectory}
                    </p>
                    {/* Shifted into 0…2 because Sparkline plots magnitudes;
                        keeping raw −1…+1 would clip everything negative. */}
                    <Sparkline
                      data={data.sentiment_trajectory.map((v) => v + 1)}
                      stroke="#0d9488"
                    />
                  </div>
                )}
                {data.analyzer && (
                  <p className="text-[11px] text-muted-foreground">
                    {c.thread.analyzer}: {data.analyzer}
                  </p>
                )}
              </div>
            )}

            {/* Thread */}
            <div className="space-y-3">
              {data.messages.length === 0 ? (
                <p className="py-8 text-center text-sm text-muted-foreground">
                  {c.thread.empty}
                </p>
              ) : (
                data.messages.map((m) => <Bubble key={m.id} message={m} locale={locale} />)
              )}
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
