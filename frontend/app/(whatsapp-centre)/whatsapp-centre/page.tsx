"use client";

/**
 * WhatsApp Command Centre — `/whatsapp-centre`.
 *
 * Conversation analytics for the Aria-on-WhatsApp bot. Six tabs behind a period
 * selector:
 *   • Overview      — KPIs + volume / peak-hour / language / sentiment / resolution.
 *   • Conversations — server-filtered table with an audited thread drill-down.
 *   • Sentiment     — daily trend, weekday×hour heatmap, flagged queue.
 *   • Intents & Gaps— top intents/topics + the unanswered-question queue.
 *   • Funnels       — booking-flow conversion and drop-off.
 *   • Bot Health    — latency, spend, template delivery, alerts.
 *
 * Access requires a `command_centre` (or `admin`) JWT — enforced client-side by
 * `<AdminGuard>` and server-side by `get_current_command_centre` on every
 * `/api/whatsapp/analytics/*` read. Every number is real (no mocked data).
 */

import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft, Ban, GitBranch, LayoutDashboard, Languages, MessageCircle,
  MessagesSquare, HeartPulse, Smile,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

import { WhatsAppOverview } from "@/components/whatsapp/WhatsAppOverview";
import { ConversationExplorer } from "@/components/whatsapp/ConversationExplorer";
import { SentimentPanel } from "@/components/whatsapp/SentimentPanel";
import { IntentInsights } from "@/components/whatsapp/IntentInsights";
import { FunnelPanel } from "@/components/whatsapp/FunnelPanel";
import { BotHealth } from "@/components/whatsapp/BotHealth";

type Tab = "overview" | "conversations" | "sentiment" | "intents" | "funnels" | "health";

function WhatsAppCentreInner() {
  const { t, isHindi, setLang } = useI18n();
  const c = t.whatsappCentre;
  const [tab, setTab] = useState<Tab>("overview");
  const [windowDays, setWindowDays] = useState(7);

  const tabs: { id: Tab; label: string; icon: React.ElementType }[] = [
    { id: "overview", label: c.nav.overview, icon: LayoutDashboard },
    { id: "conversations", label: c.nav.conversations, icon: MessagesSquare },
    { id: "sentiment", label: c.nav.sentiment, icon: Smile },
    { id: "intents", label: c.nav.intents, icon: Ban },
    { id: "funnels", label: c.nav.funnels, icon: GitBranch },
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
              <MessageCircle className="h-7 w-7 text-primary" aria-hidden /> {c.title}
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

      {/* Period — applies to every tab, since all six are window-scoped. */}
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

      {/* Tab rail */}
      <div className="mb-6 flex gap-1 overflow-x-auto rounded-xl border bg-muted/40 p-1">
        {tabs.map((tb) => (
          <button
            key={tb.id}
            onClick={() => setTab(tb.id)}
            className={cn(
              "inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium transition-all",
              tab === tb.id
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <tb.icon className="h-4 w-4" aria-hidden />
            {tb.label}
          </button>
        ))}
      </div>

      {/* Panels */}
      {tab === "overview" && <WhatsAppOverview windowDays={windowDays} />}
      {tab === "conversations" && <ConversationExplorer windowDays={windowDays} />}
      {tab === "sentiment" && <SentimentPanel windowDays={windowDays} />}
      {tab === "intents" && <IntentInsights windowDays={windowDays} />}
      {tab === "funnels" && <FunnelPanel windowDays={windowDays} />}
      {tab === "health" && <BotHealth windowDays={windowDays} />}
    </div>
  );
}

export default function WhatsAppCentrePage() {
  return (
    <AdminGuard allow={["command_centre", "admin"]} portal="whatsapp-centre">
      <WhatsAppCentreInner />
    </AdminGuard>
  );
}
