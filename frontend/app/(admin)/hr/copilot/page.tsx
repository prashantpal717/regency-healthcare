"use client";

/**
 * HR Copilot — /hr/copilot (HR programme, reuses the AI stack).
 *
 * Gated to hr_manager / admin. A chat assistant that answers HR questions
 * grounded in a live workforce snapshot (headcount, licence expiries,
 * credentialing, NABH HRM readiness, recruitment, leave). It is **advisory and
 * read-only** — it never mutates data, so there is no HITL gate (root rule #2
 * governs AI mutations). Runs offline in demo mode via the backend DemoClient.
 */

import { useRef, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation } from "@tanstack/react-query";
import { ArrowLeft, Sparkles, Send, Loader2, Info, Trash2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { copilotApi, ApiError } from "@/lib/api";
import type { CopilotTurn, CopilotContext } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

function CopilotInner() {
  const { t, isHindi } = useI18n();
  const c = t.copilot;
  const [messages, setMessages] = useState<CopilotTurn[]>([]);
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  const context = useQuery({
    queryKey: ["hr", "copilot", "context"],
    queryFn: () => copilotApi.context(),
  });

  const ask = useMutation({
    mutationFn: (question: string) =>
      copilotApi.ask({ question, history: messages, language: isHindi ? "hi" : "en" }),
    onMutate: (question) => {
      setError(null);
      setMessages((m) => [...m, { role: "user", content: question }]);
    },
    onSuccess: (res) => {
      setMessages((m) => [...m, { role: "assistant", content: res.answer }]);
      requestAnimationFrame(() => scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight }));
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : c.error),
  });

  const submit = (q: string) => {
    const question = q.trim();
    if (!question || ask.isPending) return;
    setInput("");
    ask.mutate(question);
  };

  const suggestions = [c.s1, c.s2, c.s3, c.s4];

  return (
    <div className="max-w-5xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {c.back}
      </Link>

      <div className="mb-5 flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Sparkles className="h-6 w-6 text-primary" aria-hidden /> {c.title}
          </h1>
          <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
        </div>
        {messages.length > 0 && (
          <Button variant="ghost" size="sm" onClick={() => setMessages([])}>
            <Trash2 className="h-4 w-4 mr-1" aria-hidden /> {c.clear}
          </Button>
        )}
      </div>

      <div className="grid gap-5 md:grid-cols-[1fr_280px]">
        {/* ── Chat column ── */}
        <Card className="flex flex-col h-[60vh]">
          <CardContent className="flex flex-1 flex-col gap-3 overflow-hidden p-4">
            <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto pr-1">
              {/* Greeting + suggestions */}
              {messages.length === 0 && (
                <div className="space-y-3">
                  <div className="flex gap-2">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10">
                      <Sparkles className="h-4 w-4 text-primary" aria-hidden />
                    </div>
                    <div className="rounded-lg bg-muted/50 px-3 py-2 text-sm">{c.greeting}</div>
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground mb-1.5">{c.suggestions}</p>
                    <div className="flex flex-wrap gap-2">
                      {suggestions.map((s) => (
                        <button
                          key={s}
                          onClick={() => submit(s)}
                          className="rounded-full border px-3 py-1 text-xs hover:bg-accent/50 transition-colors"
                        >
                          {s}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {messages.map((m, i) => (
                <div key={i} className={cn("flex gap-2", m.role === "user" && "flex-row-reverse")}>
                  {m.role === "assistant" && (
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10">
                      <Sparkles className="h-4 w-4 text-primary" aria-hidden />
                    </div>
                  )}
                  <div
                    className={cn(
                      "max-w-[80%] rounded-lg px-3 py-2 text-sm whitespace-pre-wrap",
                      m.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted/50",
                    )}
                  >
                    {m.content}
                  </div>
                </div>
              ))}

              {ask.isPending && (
                <div className="flex gap-2">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10">
                    <Sparkles className="h-4 w-4 text-primary" aria-hidden />
                  </div>
                  <div className="rounded-lg bg-muted/50 px-3 py-2 text-sm text-muted-foreground inline-flex items-center gap-2">
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {c.thinking}
                  </div>
                </div>
              )}
            </div>

            {error && <p className="text-xs text-destructive">{error}</p>}

            {/* Composer */}
            <form
              onSubmit={(e) => { e.preventDefault(); submit(input); }}
              className="flex items-center gap-2 border-t pt-3"
            >
              <Input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={c.placeholder}
                disabled={ask.isPending}
              />
              <Button type="submit" disabled={!input.trim() || ask.isPending} aria-label={c.send}>
                {ask.isPending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Send className="h-4 w-4" aria-hidden />}
              </Button>
            </form>
            <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <Info className="h-3 w-3" aria-hidden /> {c.readOnlyNote}
            </p>
          </CardContent>
        </Card>

        {/* ── Live snapshot sidebar ── */}
        <div className="space-y-3">
          <p className="text-sm font-semibold">{c.snapshot}</p>
          {context.data ? <Snapshot ctx={context.data} /> : <div className="h-48 rounded-xl bg-muted/40 animate-pulse" />}
        </div>
      </div>
    </div>
  );
}

function Snapshot({ ctx }: { ctx: CopilotContext }) {
  const { t } = useI18n();
  const c = t.copilot;
  const tone = (v: number) => (v >= 90 ? "text-emerald-600" : v >= 70 ? "text-amber-600" : "text-red-600");
  return (
    <Card>
      <CardContent className="space-y-3 p-4 text-sm">
        <Stat label={c.headcount} value={`${ctx.headcount.total_active}`} hint={`${ctx.headcount.clinical} ${c.clinical}`} />
        <Stat
          label={c.expiringLicences}
          value={`${ctx.licences.expiring_soon}`}
          hint={ctx.licences.expired ? `${ctx.licences.expired} ${c.expired}` : undefined}
          alert={ctx.licences.expiring_soon > 0 || ctx.licences.expired > 0}
        />
        <div>
          <p className="text-xs text-muted-foreground">{c.nabhReadiness}</p>
          <p className={cn("text-xl font-bold", tone(ctx.nabh_hrm.readiness_score))}>
            {ctx.nabh_hrm.readiness_score}%
            <span className="ml-2 text-xs font-normal text-muted-foreground">{ctx.nabh_hrm.staff_with_gaps} {c.staffGaps}</span>
          </p>
        </div>
        <Stat label={c.pendingCredentialing} value={`${ctx.credentialing.pending_review}`} alert={ctx.credentialing.pending_review > 0} />
        <Stat label={c.openRequisitions} value={`${ctx.recruitment.open_requisitions}`} hint={`${ctx.recruitment.active_candidates} ${c.candidates}`} />
        <Stat label={c.pendingLeave} value={`${ctx.leave.pending_requests}`} alert={ctx.leave.pending_requests > 0} />
      </CardContent>
    </Card>
  );
}

function Stat({ label, value, hint, alert }: { label: string; value: string; hint?: string; alert?: boolean }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="flex items-center gap-2">
        {hint && <span className="text-[11px] text-muted-foreground">{hint}</span>}
        <Badge variant={alert ? "destructive" : "secondary"}>{value}</Badge>
      </span>
    </div>
  );
}

export default function HRCopilotPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <CopilotInner />
    </AdminGuard>
  );
}
