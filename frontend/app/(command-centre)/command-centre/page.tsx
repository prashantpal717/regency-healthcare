"use client";

/**
 * Aria-Voice Command Centre — `/command-centre`.
 *
 * Internal voice-operations dashboard for the AI phone agent. Four tabs behind
 * a period selector:
 *   • Overview     — real KPIs + call-volume / language / intent / sentiment charts.
 *   • Live Calls   — SSE-driven monitor of active calls + live transcript.
 *   • Call History — filterable log with per-call drill-down.
 *   • Agent Health — Sarvam / Exotel / local-process telemetry + alerts.
 *
 * Access requires a `command_centre` (or `admin`) JWT — enforced client-side by
 * `<AdminGuard>` and server-side by `get_current_command_centre` on every
 * `/api/voice/*` read. Every number is real (no mocked data).
 */

import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft, PhoneCall, Languages, LayoutDashboard, Radio, History, HeartPulse,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

import { AnalyticsOverview } from "@/components/voice/AnalyticsOverview";
import { LiveCallMonitor } from "@/components/voice/LiveCallMonitor";
import { CallHistory } from "@/components/voice/CallHistory";
import { AgentHealth } from "@/components/voice/AgentHealth";

type Tab = "overview" | "live" | "calls" | "health";

function CommandCentreInner() {
  const { t, isHindi, setLang } = useI18n();
  const c = t.commandCentre;
  const [tab, setTab] = useState<Tab>("overview");
  const [windowDays, setWindowDays] = useState(7);

  const tabs: { id: Tab; label: string; icon: React.ElementType }[] = [
    { id: "overview", label: c.nav.overview, icon: LayoutDashboard },
    { id: "live", label: c.nav.live, icon: Radio },
    { id: "calls", label: c.nav.calls, icon: History },
    { id: "health", label: c.nav.health, icon: HeartPulse },
  ];

  return (
    <div className="pb-10">
      <Link
        href="/staff-portal"
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-primary"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {c.back}
      </Link>

      {/* Hero */}
      <div className="relative mb-5 overflow-hidden rounded-2xl border bg-gradient-to-br from-primary/10 via-card to-card p-6">
        <div className="pointer-events-none absolute -right-10 -top-10 h-40 w-40 rounded-full bg-primary/10 blur-3xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="mb-2 text-[11px] font-bold tracking-[0.2em] text-primary">{c.eyebrow}</p>
            <h1 className="flex items-center gap-2.5 text-2xl font-bold tracking-tight">
              <PhoneCall className="h-7 w-7 text-primary" aria-hidden /> {c.title}
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{c.subtitle}</p>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="success" className="gap-1.5">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
              {c.liveBadge}
            </Badge>
            <Button variant="outline" size="sm" onClick={() => setLang(isHindi ? "en" : "hi")}>
              <Languages className="mr-1 h-4 w-4" aria-hidden />
              {isHindi ? "EN" : "हिन्दी"}
            </Button>
          </div>
        </div>
      </div>

      {/* Period (Overview only) */}
      {tab === "overview" && (
        <div className="mb-5 flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3">
          <span className="text-xs font-medium text-muted-foreground">{c.period.label}</span>
          <Select value={String(windowDays)} onValueChange={(v) => setWindowDays(Number(v))}>
            <SelectTrigger className="h-9 w-[160px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="1">{c.period.today}</SelectItem>
              <SelectItem value="7">{c.period.last7}</SelectItem>
              <SelectItem value="30">{c.period.last30}</SelectItem>
              <SelectItem value="90">{c.period.last90}</SelectItem>
            </SelectContent>
          </Select>
        </div>
      )}

      {/* Tab rail */}
      <div className="mb-6 flex gap-1 overflow-x-auto rounded-xl border bg-muted/40 p-1">
        {tabs.map((tb) => (
          <button
            key={tb.id}
            onClick={() => setTab(tb.id)}
            className={cn(
              "inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium transition-all",
              tab === tb.id ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
            )}
          >
            <tb.icon className="h-4 w-4" aria-hidden />
            {tb.label}
          </button>
        ))}
      </div>

      {/* Panels */}
      {tab === "overview" && <AnalyticsOverview windowDays={windowDays} />}
      {tab === "live" && <LiveCallMonitor />}
      {tab === "calls" && <CallHistory />}
      {tab === "health" && <AgentHealth />}
    </div>
  );
}

export default function CommandCentrePage() {
  return (
    <AdminGuard allow={["command_centre", "admin"]} portal="command-centre">
      <CommandCentreInner />
    </AdminGuard>
  );
}
