"use client";

/**
 * Per-call drill-down dialog (Command Centre → Call History).
 *
 * Loads `/api/voice/calls/{id}` on open and shows the full transcript plus the
 * post-call intelligence panel. Analytics is `pending` until the Phase-3
 * pipeline runs, so it degrades to an explanatory note rather than blanks.
 *
 * @module
 */

import { Phone, Clock, Hash, ShieldCheck, ShieldAlert, Cpu } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { useVoiceCall } from "@/lib/hooks/useVoice";
import { StatusPill, OutcomePill, SentimentPill, GroundingTag } from "./pills";
import { fmtDateTime, fmtDuration } from "./format";

export function CallDetailDialog({
  callId, open, onClose,
}: {
  callId: string | null;
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const c = t.commandCentre;
  const { data: call, isLoading } = useVoiceCall(open ? callId : null);

  const analytics = call?.analytics;
  const analyticsReady = analytics && analytics.processing_status === "done";

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Phone className="h-4 w-4 text-primary" />
            {call?.caller_msisdn_masked ?? "—"}
            {call && <StatusPill status={call.status} />}
          </DialogTitle>
          <DialogDescription className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
            <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" />{fmtDateTime(call?.started_at)}</span>
            <span className="inline-flex items-center gap-1">{fmtDuration(call?.duration_seconds)}</span>
            <span className="inline-flex items-center gap-1 uppercase">{call?.language ?? "—"}</span>
            {call?.outcome && <OutcomePill outcome={call.outcome} />}
          </DialogDescription>
        </DialogHeader>

        {isLoading || !call ? (
          <p className="py-12 text-center text-sm text-muted-foreground">{c.common.loading}</p>
        ) : (
          <div className="space-y-5">
            {/* Post-call intelligence */}
            <div className="rounded-xl border p-4">
              <h4 className="mb-3 text-sm font-semibold">{c.detail.analytics}</h4>
              {analyticsReady ? (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <Field label={c.detail.intent} value={analytics!.intent ?? c.common.na} />
                    <Field label={c.detail.sentiment} value={<SentimentPill sentiment={analytics!.sentiment} />} />
                    <Field label={c.detail.resolution} value={analytics!.resolution ?? c.common.na} />
                  </div>
                  {analytics!.summary && (
                    <Field label={c.detail.summary} value={<span className="text-sm">{analytics!.summary}</span>} />
                  )}
                  {Array.isArray(analytics!.flags) && analytics!.flags.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {analytics!.flags.map((f, i) => (
                        <span key={i} className="rounded-full bg-amber-500/15 px-2 py-0.5 text-xs text-amber-400">
                          {String(f)}
                        </span>
                      ))}
                    </div>
                  )}
                  {analytics!.model_used && (
                    <p className="flex items-center gap-1 text-[11px] text-muted-foreground">
                      <Cpu className="h-3 w-3" /> {c.detail.model}: {analytics!.model_used}
                    </p>
                  )}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">{c.detail.pendingNote}</p>
              )}
            </div>

            {/* Transcript */}
            <div>
              <h4 className="mb-3 text-sm font-semibold">{c.detail.transcript}</h4>
              {call.turns.length === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground">{c.detail.noTranscript}</p>
              ) : (
                <div className="space-y-3">
                  {call.turns
                    .filter((turn) => turn.role === "caller" || turn.role === "agent")
                    .map((turn) => {
                      const isCaller = turn.role === "caller";
                      return (
                        <div key={turn.seq} className={cn("flex", isCaller ? "justify-start" : "justify-end")}>
                          <div
                            className={cn(
                              "max-w-[80%] rounded-2xl px-3.5 py-2 text-sm",
                              isCaller ? "rounded-tl-sm bg-muted" : "rounded-tr-sm bg-primary/15",
                            )}
                          >
                            <div className="mb-0.5 flex items-center gap-2">
                              <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                                {isCaller ? c.live.callerRole : c.live.agent}
                              </span>
                              {isCaller && <GroundingTag source={turn.grounding_source} />}
                            </div>
                            <p className="leading-snug">{turn.text}</p>
                          </div>
                        </div>
                      );
                    })}
                </div>
              )}
            </div>

            {/* Meta */}
            <div className="grid grid-cols-2 gap-3 border-t pt-4 text-xs sm:grid-cols-3">
              <Field
                label={c.detail.consent}
                value={
                  <span className={cn("inline-flex items-center gap-1", call.consent_captured ? "text-emerald-400" : "text-amber-400")}>
                    {call.consent_captured ? <ShieldCheck className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
                    {call.consent_captured ? c.detail.consentYes : c.detail.consentNo}
                  </span>
                }
              />
              {call.escalation_reason && <Field label={c.detail.escalationReason} value={call.escalation_reason} />}
              <Field label={c.detail.callId} value={<span className="inline-flex items-center gap-1 font-mono"><Hash className="h-3 w-3" />{call.call_sid}</span>} />
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <div className="text-sm font-medium">{value}</div>
    </div>
  );
}
