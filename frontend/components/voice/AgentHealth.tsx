"use client";

/**
 * Command Centre → Agent Health tab.
 *
 * Latest heartbeat from `/api/voice/health` plus server-derived alerts. The
 * latency cards read a rolling 15-minute window collected by the sidecar's
 * `voice_metrics` observer, so between calls they legitimately go back to an
 * em dash — no recent samples, rather than a stale number dressed up as live.
 *
 * @module
 */

import { Activity, Timer, AlertTriangle, Wifi, WifiOff, Server, Cpu, Link2, Clock, Radio } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { useVoiceHealth } from "@/lib/hooks/useVoice";
import { fmtAgo, fmtMs, fmtPct, fmtUptime } from "./format";

const STATUS_STYLE: Record<string, { ring: string; text: string; dot: string }> = {
  ok: { ring: "border-emerald-200 bg-emerald-50", text: "text-emerald-700", dot: "bg-emerald-500" },
  degraded: { ring: "border-amber-200 bg-amber-50", text: "text-amber-700", dot: "bg-amber-500" },
  down: { ring: "border-red-200 bg-red-50", text: "text-red-700", dot: "bg-red-500" },
  unknown: { ring: "border-border bg-muted/30", text: "text-muted-foreground", dot: "bg-muted-foreground" },
};

function Metric({
  label, value, icon: Icon, hint,
}: {
  label: string;
  value: React.ReactNode;
  icon: React.ElementType;
  hint?: string;
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
          <Icon className="h-3.5 w-3.5" /> {label}
        </div>
        <p className="mt-1.5 text-xl font-bold tracking-tight">{value}</p>
        {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
}

export function AgentHealth() {
  const { t } = useI18n();
  const c = t.commandCentre;
  const { data, isLoading } = useVoiceHealth();

  if (isLoading && !data) {
    return <p className="py-16 text-center text-sm text-muted-foreground">{c.common.loading}</p>;
  }

  const status = data?.status ?? "unknown";
  const style = STATUS_STYLE[status] ?? STATUS_STYLE.unknown;
  const labels = c.health_status as Record<string, string>;
  const h = data?.latest;

  return (
    <div className="space-y-5">
      {/* Overall status banner */}
      <div className={cn("flex items-center justify-between rounded-xl border p-4", style.ring)}>
        <div className="flex items-center gap-3">
          <span className="relative flex h-3 w-3">
            {status === "ok" && <span className={cn("absolute inline-flex h-full w-full animate-ping rounded-full opacity-75", style.dot)} />}
            <span className={cn("relative inline-flex h-3 w-3 rounded-full", style.dot)} />
          </span>
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{c.health.overall}</p>
            <p className={cn("text-lg font-bold", style.text)}>{labels[status] ?? status}</p>
          </div>
        </div>
        {h?.ts && (
          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
            <Clock className="h-3.5 w-3.5" /> {c.health.lastBeat}: {fmtAgo(h.ts)}
          </span>
        )}
      </div>

      {!h ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-muted-foreground">{c.health.noData}</CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-4">
          <Metric label={c.health.llmTtft} value={fmtMs(h.sarvam_llm_ttft_ms)} icon={Timer} hint={c.health.target} />
          <Metric label={c.health.sttLatency} value={fmtMs(h.sarvam_stt_latency_ms)} icon={Activity} />
          <Metric label={c.health.ttsTtfb} value={fmtMs(h.sarvam_tts_ttfb_ms)} icon={Activity} />
          <Metric label={c.health.errorRate} value={fmtPct(h.sarvam_error_rate)} icon={AlertTriangle} />
          <Metric
            label={c.health.exotel}
            value={
              h.exotel_webhook_ok == null ? "—" : (
                <span className={cn("inline-flex items-center gap-1.5", h.exotel_webhook_ok ? "text-emerald-600" : "text-red-600")}>
                  {h.exotel_webhook_ok ? <Wifi className="h-4 w-4" /> : <WifiOff className="h-4 w-4" />}
                  {h.exotel_webhook_ok ? c.health.exotelOk : c.health.exotelFail}
                </span>
              )
            }
            icon={Wifi}
          />
          <Metric label={c.health.uptime} value={fmtUptime(h.uptime_seconds)} icon={Server} />
          <Metric label={c.health.activeCalls} value={h.active_calls ?? "—"} icon={Radio} />
          <Metric label={c.health.memory} value={h.rss_mb != null ? `${h.rss_mb} MB` : "—"} icon={Cpu} />
          {h.tunnel_url && (
            <Metric
              label={c.health.tunnel}
              value={<span className="truncate text-sm font-medium" title={h.tunnel_url}>{h.tunnel_url.replace(/^https?:\/\//, "")}</span>}
              icon={Link2}
            />
          )}
        </div>
      )}

      {/* Alerts */}
      <Card>
        <CardContent className="p-5">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <AlertTriangle className="h-4 w-4 text-amber-500" /> {c.health.alerts}
          </h3>
          {!data || data.alerts.length === 0 ? (
            <p className="text-sm text-muted-foreground">{c.health.noAlerts}</p>
          ) : (
            <ul className="space-y-2">
              {data.alerts.map((a, i) => (
                <li
                  key={i}
                  className={cn(
                    "flex items-start gap-2 rounded-lg border px-3 py-2 text-sm",
                    a.level === "critical" ? "border-red-200 bg-red-50 text-red-700" : "border-amber-200 bg-amber-50 text-amber-700",
                  )}
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{a.message}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
