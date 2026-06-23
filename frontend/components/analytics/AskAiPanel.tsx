"use client";

/**
 * Ask-AI panel — the conversational analytics surface, extracted from the
 * old single-purpose page so it can live as one tab inside the redesigned
 * dashboard. Behaviour is unchanged: a bilingual, read-only, no-mutation
 * chat that returns grounded answers with full provenance (route taken,
 * certified flag, generated SQL + tables), alongside the certified-metrics
 * catalogue and the immutable audit trail.
 */

import { useRef, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Send, Loader2, ChevronDown, ShieldCheck, Trash2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { analyticsApi, ApiError } from "@/lib/api";
import type { AnalyticsAnswer } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  meta?: AnalyticsAnswer;
}

type AnalyticsStrings = ReturnType<typeof useI18n>["t"]["analytics"];

function decisionLabel(decision: string, a: AnalyticsStrings): string {
  if (decision === "answered") return a.decisionAnswered;
  if (decision === "blocked") return a.decisionBlocked;
  return a.decisionNoData;
}

export function AskAiPanel() {
  const { t, isHindi } = useI18n();
  const a = t.analytics;
  const qc = useQueryClient();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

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
    <div className="grid gap-5 lg:grid-cols-[1fr_300px]">
      {/* ── Chat column ── */}
      <Card className="flex h-[62vh] flex-col">
        <CardContent className="flex flex-1 flex-col gap-3 overflow-hidden p-4">
          <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto pr-1">
            {messages.length === 0 && (
              <div className="flex h-full flex-col items-center justify-center text-center text-muted-foreground">
                <ShieldCheck className="mb-3 h-10 w-10 text-primary/60" aria-hidden />
                <p className="font-medium text-foreground">{a.emptyTitle}</p>
                <p className="mt-1 max-w-sm text-sm">{a.emptyBody}</p>
              </div>
            )}

            {messages.map((m, i) =>
              m.role === "user" ? (
                <div key={i} className="flex justify-end">
                  <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-primary px-4 py-2 text-sm text-primary-foreground">
                    {m.content}
                  </div>
                </div>
              ) : (
                <AssistantBubble key={i} message={m} a={a} />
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
                  className="rounded-full border px-3 py-1 text-xs text-muted-foreground transition-colors hover:border-primary hover:text-primary"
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
              placeholder={a.placeholder}
              aria-label={a.placeholder}
            />
            <Button type="submit" disabled={ask.isPending || !input.trim()}>
              <Send className="h-4 w-4" aria-hidden />
              <span className="sr-only">{a.send}</span>
            </Button>
            {messages.length > 0 && (
              <Button type="button" variant="ghost" size="icon" onClick={() => setMessages([])}>
                <Trash2 className="h-4 w-4" aria-hidden />
                <span className="sr-only">{a.clear}</span>
              </Button>
            )}
          </form>
        </CardContent>
      </Card>

      {/* ── Side rail: certified metrics + recent audit ── */}
      <div className="space-y-5">
        <Card>
          <CardContent className="p-4">
            <p className="text-sm font-semibold">{a.metricsTitle}</p>
            <p className="mb-3 text-[11px] text-muted-foreground">{a.metricsSubtitle}</p>
            <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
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
            <p className="mb-3 text-[11px] text-muted-foreground">{a.auditSubtitle}</p>
            <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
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
  );
}

function AssistantBubble({ message, a }: { message: ChatMessage; a: AnalyticsStrings }) {
  const [open, setOpen] = useState(false);
  const meta = message.meta;

  return (
    <div className="flex justify-start">
      <div className="max-w-[88%] space-y-2 rounded-2xl rounded-bl-sm bg-muted px-4 py-3 text-sm">
        <p className="whitespace-pre-wrap">{message.content}</p>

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
              <ChevronDown
                className={`h-3 w-3 transition-transform ${open ? "rotate-180" : ""}`}
                aria-hidden
              />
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
