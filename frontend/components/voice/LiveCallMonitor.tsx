"use client";

/**
 * Command Centre → Live Calls tab.
 *
 * Real-time monitor driven by the backend SSE broker. On mount it seeds the
 * active-call list from `/api/voice/live`, then opens an `EventSource` to
 * `/api/voice/live/stream?token=…` and applies `call_started` / `turn` /
 * `call_ended` events. Selecting a call shows its transcript building live.
 *
 * Security: the stream carries transcript text, so it is JWT-gated via the
 * token query param (EventSource can't set headers). Native EventSource also
 * auto-reconnects, so a dropped connection recovers without a page reload.
 *
 * @remarks `(command-centre)` group only (command_centre / admin).
 */

import * as React from "react";
import { PhoneCall, Radio, Wifi, WifiOff, MessageSquare } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { voiceApi, type VoiceLiveEvent } from "@/lib/api";
import { useVoiceLiveSnapshot } from "@/lib/hooks/useVoice";
import { StatusPill, GroundingTag } from "./pills";
import { fmtAgo } from "./format";

type LiveCall = {
  call_sid: string;
  caller_msisdn_masked?: string | null;
  language?: string | null;
  turn_count?: number;
  started_at?: string | null;
};

type TurnItem = {
  seq: number;
  role: string;
  text: string;
  grounding_source: string | null;
  at: string | null;
};

export function LiveCallMonitor() {
  const { t } = useI18n();
  const c = t.commandCentre;
  const token = useAppStore((s) => s.token);
  const snapshot = useVoiceLiveSnapshot();

  const [calls, setCalls] = React.useState<Record<string, LiveCall>>({});
  const [transcripts, setTranscripts] = React.useState<Record<string, TurnItem[]>>({});
  const [selected, setSelected] = React.useState<string | null>(null);
  const [conn, setConn] = React.useState<"connecting" | "connected" | "disconnected">("connecting");

  // Seed the active set from the REST snapshot (covers calls already in
  // progress before this page opened, and reconciles missed events).
  React.useEffect(() => {
    if (!snapshot.data) return;
    setCalls((prev) => {
      const next = { ...prev };
      for (const row of snapshot.data!) {
        next[row.call_sid] = {
          call_sid: row.call_sid,
          caller_msisdn_masked: row.caller_msisdn_masked,
          language: row.language,
          turn_count: row.turn_count,
          started_at: row.started_at,
        };
      }
      return next;
    });
  }, [snapshot.data]);

  // Live SSE subscription.
  React.useEffect(() => {
    if (!token) return;
    const es = new EventSource(voiceApi.liveStreamUrl(token));
    es.onopen = () => setConn("connected");
    es.onerror = () => setConn("disconnected"); // EventSource retries on its own
    es.onmessage = (e) => {
      let ev: VoiceLiveEvent;
      try {
        ev = JSON.parse(e.data) as VoiceLiveEvent;
      } catch {
        return;
      }
      if (ev.type === "call_started") {
        const call = ev.call;
        setCalls((prev) => ({
          ...prev,
          [call.call_sid]: {
            call_sid: call.call_sid,
            caller_msisdn_masked: call.caller_msisdn_masked ?? null,
            language: call.language ?? null,
            turn_count: call.turn_count ?? 0,
            started_at: call.started_at ?? null,
          },
        }));
        setTranscripts((prev) => ({ ...prev, [call.call_sid]: prev[call.call_sid] ?? [] }));
      } else if (ev.type === "turn") {
        const sid = ev.call_sid;
        setTranscripts((prev) => ({
          ...prev,
          [sid]: [...(prev[sid] ?? []), ev.turn],
        }));
        setCalls((prev) =>
          prev[sid] ? { ...prev, [sid]: { ...prev[sid], turn_count: ev.turn.seq } } : prev,
        );
      } else if (ev.type === "call_ended") {
        const sid = ev.call_sid;
        setCalls((prev) => {
          const next = { ...prev };
          delete next[sid]; // drop from the active list
          return next;
        });
        // Reconcile aggregates/history after a call closes.
        void snapshot.refetch();
      }
    };
    return () => es.close();
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  const active = Object.values(calls);
  const selectedTurns = selected ? transcripts[selected] ?? [] : [];
  const selectedCall = selected ? calls[selected] : null;

  return (
    <div className="space-y-4">
      {/* connection bar */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm">
          <span className="relative flex h-2.5 w-2.5">
            {conn === "connected" && (
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
            )}
            <span
              className={cn(
                "relative inline-flex h-2.5 w-2.5 rounded-full",
                conn === "connected" ? "bg-emerald-400" : conn === "connecting" ? "bg-amber-400" : "bg-red-400",
              )}
            />
          </span>
          <span className="font-medium">
            {conn === "connected" ? c.live.connected : conn === "connecting" ? c.live.connecting : c.live.disconnected}
          </span>
          {conn === "connected" ? (
            <Wifi className="h-4 w-4 text-muted-foreground" />
          ) : (
            <WifiOff className="h-4 w-4 text-muted-foreground" />
          )}
        </div>
        <span className="text-sm text-muted-foreground">
          {active.length} {c.kpi.activeCalls.toLowerCase()}
        </span>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,360px)_1fr]">
        {/* active call list */}
        <div className="space-y-3">
          {active.length === 0 && (
            <Card>
              <CardContent className="flex flex-col items-center gap-2 py-12 text-center">
                <Radio className="h-8 w-8 text-muted-foreground/50" />
                <p className="text-sm text-muted-foreground">{c.live.empty}</p>
              </CardContent>
            </Card>
          )}
          {active.map((call) => (
            <button
              key={call.call_sid}
              onClick={() => setSelected(call.call_sid)}
              className={cn(
                "w-full rounded-xl border bg-card p-4 text-left transition-all hover:border-primary/50 hover:shadow-md",
                selected === call.call_sid && "border-primary ring-1 ring-primary/40",
              )}
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="flex items-center gap-2 font-medium">
                  <PhoneCall className="h-4 w-4 text-primary" />
                  {call.caller_msisdn_masked ?? "—"}
                </span>
                <StatusPill status="active" />
              </div>
              <div className="flex items-center gap-3 text-xs text-muted-foreground">
                <span className="uppercase">{call.language ?? "—"}</span>
                <span>· {call.turn_count ?? 0} {c.live.turns.toLowerCase()}</span>
                <span>· {fmtAgo(call.started_at)}</span>
              </div>
            </button>
          ))}
        </div>

        {/* live transcript */}
        <Card className="min-h-[24rem]">
          <CardContent className="p-5">
            <div className="mb-4 flex items-center gap-2">
              <MessageSquare className="h-4 w-4 text-primary" />
              <h3 className="text-sm font-semibold">{c.live.transcript}</h3>
              {selectedCall && (
                <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-red-500/15 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-red-400">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
                  {c.live.liveNow}
                </span>
              )}
            </div>

            {!selected ? (
              <p className="py-16 text-center text-sm text-muted-foreground">{c.live.selectHint}</p>
            ) : selectedTurns.length === 0 ? (
              <p className="py-16 text-center text-sm text-muted-foreground">{c.live.waiting}</p>
            ) : (
              <div className="space-y-3">
                {selectedTurns
                  .filter((turn) => turn.role === "caller" || turn.role === "agent")
                  .map((turn, i) => {
                    const isCaller = turn.role === "caller";
                    return (
                      <div key={`${turn.seq}-${i}`} className={cn("flex", isCaller ? "justify-start" : "justify-end")}>
                        <div
                          className={cn(
                            "max-w-[80%] rounded-2xl px-3.5 py-2 text-sm",
                            isCaller ? "rounded-tl-sm bg-muted" : "rounded-tr-sm bg-primary/15 text-foreground",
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
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
