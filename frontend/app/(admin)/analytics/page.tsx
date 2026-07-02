"use client";

/**
 * Leadership Analytics — /analytics (AI analytics platform MVP).
 *
 * Gated to leadership_analytics / admin. A bilingual (EN/हिन्दी) chat that asks
 * across Operations, Billing and HR in plain language and returns grounded,
 * no-hallucination answers with full provenance: the route taken (direct vs.
 * cross-domain planner), whether the answer is certified, the generated SQL +
 * tables touched, the certified metric definitions ("how was this calculated?"),
 * and an immutable audit trail. Read-only — no mutations, so no HITL gate.
 *
 * Runs offline against synthetic data via the backend's deterministic demo
 * path; the live LLM path lights up when an OpenAI key is configured.
 */

import { useRef, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, BarChart3, Send, Loader2, ChevronDown, ShieldCheck, Trash2, Languages,
  Mic, Volume2, VolumeX,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useSpeech } from "@/lib/hooks/useSpeech";
import { analyticsApi, ApiError } from "@/lib/api";
import type { AnalyticsAnswer } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { ResultChart } from "@/components/analytics/ResultChart";
import { cn } from "@/lib/utils";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  meta?: AnalyticsAnswer;
}

function decisionLabel(decision: string, a: ReturnType<typeof useI18n>["t"]["analytics"]): string {
  if (decision === "answered") return a.decisionAnswered;
  if (decision === "blocked") return a.decisionBlocked;
  return a.decisionNoData;
}

function AnalyticsInner() {
  const { t, isHindi, setLang } = useI18n();
  const a = t.analytics;
  const qc = useQueryClient();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [voiceOn, setVoiceOn] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const speech = useSpeech(isHindi);

  const metrics = useQuery({
    queryKey: ["analytics", "metrics"],
    queryFn: () => analyticsApi.metrics(),
  });
  const audit = useQuery({
    queryKey: ["analytics", "audit"],
    queryFn: () => analyticsApi.audit(10),
  });

  const ask = useMutation({
    mutationFn: (question: string) =>
      analyticsApi.ask({ question, language: isHindi ? "hi" : "en" }),
    onMutate: (question) => {
      setError(null);
      setMessages((m) => [...m, { role: "user", content: question }]);
    },
    onSuccess: (res) => {
      setMessages((m) => [...m, { role: "assistant", content: res.answer, meta: res }]);
      if (voiceOn) speech.speak(res.answer);
      qc.invalidateQueries({ queryKey: ["analytics", "audit"] });
      requestAnimationFrame(() =>
        scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight }),
      );
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : a.error),
  });

  const submit = (q: string) => {
    const question = q.trim();
    if (!question || ask.isPending) return;
    setInput("");
    ask.mutate(question);
  };

  const suggestions = [a.s1, a.s2, a.s3, a.s4];

  return (
    <div className="max-w-6xl">
      <Link
        href="/staff-portal"
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {a.back}
      </Link>

      <div className="mb-5 flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{a.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <BarChart3 className="h-6 w-6 text-primary" aria-hidden /> {a.title}
          </h1>
          <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{a.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          {speech.ttsSupported && (
            <Button
              variant={voiceOn ? "default" : "outline"}
              size="sm"
              aria-pressed={voiceOn}
              title={a.readAloud}
              onClick={() => {
                if (voiceOn) speech.stopSpeaking();
                setVoiceOn((v) => !v);
              }}
            >
              {voiceOn ? (
                <Volume2 className="h-4 w-4" aria-hidden />
              ) : (
                <VolumeX className="h-4 w-4" aria-hidden />
              )}
              <span className="sr-only">{a.readAloud}</span>
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={() => setLang(isHindi ? "en" : "hi")}>
            <Languages className="h-4 w-4 mr-1" aria-hidden />
            {isHindi ? "EN" : "हिन्दी"}
          </Button>
          {messages.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => setMessages([])}>
              <Trash2 className="h-4 w-4 mr-1" aria-hidden /> {a.clear}
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-5 md:grid-cols-[1fr_300px]">
        {/* ── Chat column ── */}
        <Card className="flex flex-col h-[64vh]">
          <CardContent className="flex flex-1 flex-col gap-3 overflow-hidden p-4">
            <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto pr-1">
              {messages.length === 0 && (
                <div className="flex h-full flex-col items-center justify-center text-center text-muted-foreground">
                  <ShieldCheck className="h-10 w-10 mb-3 text-primary/60" aria-hidden />
                  <p className="font-medium text-foreground">{a.emptyTitle}</p>
                  <p className="text-sm mt-1 max-w-sm">{a.emptyBody}</p>
                </div>
              )}

              {messages.map((m, i) =>
                m.role === "user" ? (
                  <div key={i} className="flex justify-end">
                    <div className="rounded-2xl rounded-br-sm bg-primary px-4 py-2 text-sm text-primary-foreground max-w-[80%]">
                      {m.content}
                    </div>
                  </div>
                ) : (
                  <AssistantBubble key={i} message={m} a={a} isHindi={isHindi} onAsk={submit} />
                ),
              )}

              {ask.isPending && (
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {a.thinking}
                </div>
              )}
            </div>

            {error && <p className="text-sm text-destructive">{error}</p>}

            {messages.length === 0 && (
              <div className="flex flex-wrap gap-2">
                {suggestions.map((s) => (
                  <button
                    key={s}
                    onClick={() => submit(s)}
                    className="rounded-full border px-3 py-1 text-xs text-muted-foreground hover:border-primary hover:text-primary"
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                submit(input);
              }}
              className="flex items-center gap-2"
            >
              <Input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={speech.listening ? a.listening : a.placeholder}
                aria-label={a.placeholder}
              />
              {speech.sttSupported && (
                <Button
                  type="button"
                  variant={speech.listening ? "default" : "outline"}
                  aria-pressed={speech.listening}
                  title={a.speakQuestion}
                  onClick={() => {
                    if (speech.listening) {
                      speech.stopListening();
                    } else {
                      // Spoken question → straight into the pipeline.
                      speech.startListening((transcript) => submit(transcript));
                    }
                  }}
                >
                  <Mic className={cn("h-4 w-4", speech.listening && "animate-pulse")} aria-hidden />
                  <span className="sr-only">{a.speakQuestion}</span>
                </Button>
              )}
              <Button type="submit" disabled={ask.isPending || !input.trim()}>
                <Send className="h-4 w-4" aria-hidden />
                <span className="sr-only">{a.send}</span>
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* ── Side rail: certified metrics + recent audit ── */}
        <div className="space-y-5">
          <Card>
            <CardContent className="p-4">
              <p className="text-sm font-semibold">{a.metricsTitle}</p>
              <p className="text-[11px] text-muted-foreground mb-3">{a.metricsSubtitle}</p>
              <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                {(metrics.data ?? []).map((m) => (
                  <div key={`${m.domain}.${m.key}`} className="text-xs">
                    <span className="font-medium">{isHindi ? m.label_hi : m.label_en}</span>
                    <span className="text-muted-foreground"> · {m.domain}</span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="p-4">
              <p className="text-sm font-semibold">{a.auditTitle}</p>
              <p className="text-[11px] text-muted-foreground mb-3">{a.auditSubtitle}</p>
              <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                {(audit.data ?? []).length === 0 && (
                  <p className="text-xs text-muted-foreground">{a.auditEmpty}</p>
                )}
                {(audit.data ?? []).map((row) => (
                  <div key={row.id} className="text-[11px] leading-tight">
                    <span className="text-muted-foreground">{decisionLabel(row.decision, a)}</span>
                    {" · "}
                    <span>{row.question}</span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

function AssistantBubble({
  message,
  a,
  isHindi,
  onAsk,
}: {
  message: ChatMessage;
  a: ReturnType<typeof useI18n>["t"]["analytics"];
  isHindi: boolean;
  onAsk: (question: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const meta = message.meta;

  return (
    <div className="flex justify-start">
      <div className="rounded-2xl rounded-bl-sm bg-muted px-4 py-3 text-sm max-w-[88%] space-y-2">
        <p className="whitespace-pre-wrap">{message.content}</p>

        {/* Conditional visualisation — shape-detected charts for the rows. */}
        {meta && meta.decision === "answered" && meta.results.length > 0 && (
          <ResultChart results={meta.results} isHindi={isHindi} />
        )}

        {/* No-data → clickable certified capabilities (ask with one tap). */}
        {meta && meta.decision === "no_data" && meta.suggestions.length > 0 && (
          <div className="pt-1">
            <p className="mb-1 text-[11px] font-medium text-muted-foreground">{a.canAsk}</p>
            <div className="flex flex-wrap gap-1.5">
              {meta.suggestions.map((s) => (
                <button
                  key={s}
                  onClick={() => onAsk(s)}
                  className="rounded-full border px-2.5 py-0.5 text-[11px] text-muted-foreground hover:border-primary hover:text-primary"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {meta && (
          <div className="flex flex-wrap items-center gap-1.5 pt-1">
            <Badge variant={meta.route === "planner" ? "default" : "secondary"}>
              {meta.route === "planner" ? a.planner : a.fast}
            </Badge>
            {meta.decision === "answered" && (
              <Badge variant={meta.certified ? "default" : "outline"}>
                {meta.certified ? a.certified : a.uncertified}
              </Badge>
            )}
            {meta.domains.length > 0 && (
              <span className="text-[11px] text-muted-foreground">{meta.domains.join(" · ")}</span>
            )}
          </div>
        )}

        {meta && Object.keys(meta.generated_sql).length > 0 && (
          <div>
            <button
              onClick={() => setOpen((o) => !o)}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-primary"
            >
              <ChevronDown className={`h-3 w-3 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
              {open ? a.hideSql : a.showSql}
            </button>

            {open && (
              <div className="mt-2 space-y-2 rounded-lg bg-background/60 p-2 text-[11px]">
                {meta.metrics_used.length > 0 && (
                  <p>
                    <span className="font-semibold">{a.metricsUsedLabel}:</span>{" "}
                    {meta.metrics_used.join(", ")}
                  </p>
                )}
                {meta.plan.length > 0 && (
                  <div>
                    <p className="font-semibold">{a.planLabel}:</p>
                    <ol className="list-decimal pl-4 text-muted-foreground">
                      {meta.plan.map((step, i) => (
                        <li key={i}>{step}</li>
                      ))}
                    </ol>
                  </div>
                )}
                {Object.entries(meta.generated_sql).map(([domain, sql]) => (
                  <div key={domain}>
                    <p className="font-semibold">
                      {a.generatedSql} · {domain}
                    </p>
                    <pre className="overflow-x-auto whitespace-pre-wrap rounded bg-muted p-2 font-mono text-[10px]">
                      {sql}
                    </pre>
                  </div>
                ))}
                <p className="text-muted-foreground">
                  {a.tables}: {meta.tables_touched.join(", ") || "—"} · {a.rowsLabel}:{" "}
                  {meta.row_count ?? 0}
                </p>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default function AnalyticsPage() {
  return (
    <AdminGuard allow={["leadership_analytics", "admin"]} portal="analytics">
      <AnalyticsInner />
    </AdminGuard>
  );
}
