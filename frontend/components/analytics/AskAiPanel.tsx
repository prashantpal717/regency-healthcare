"use client";

/**
 * Ask-AI panel — the conversational analytics surface and the MVP's USP.
 *
 * A premium, "AI-flair" light redesign: a connected-data-sources strip showing
 * all six grounded domains (Operations · Billing · HR · Patients · Doctors ·
 * Inventory), a gradient AI identity, an inviting empty state with categorized
 * starter prompts, animated thinking dots, a glowing composer, and richer
 * grounded answer cards with colored domain pills + a certified badge.
 *
 * Behaviour is unchanged from the original: bilingual, read-only (no mutations,
 * no HITL gate), and every number traces to a real query result with full
 * provenance (route taken, certified flag, generated SQL + tables touched).
 */

import { useRef, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Send, Loader2, ChevronDown, Sparkles, Trash2, ShieldCheck, Database,
  Activity, Wallet, Users, HeartPulse, Stethoscope, Package, BadgeCheck,
  Mic, Volume2, VolumeX,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useSpeech } from "@/lib/hooks/useSpeech";
import { analyticsApi, ApiError } from "@/lib/api";
import type { AnalyticsAnswer } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { ResultChart } from "@/components/analytics/ResultChart";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  meta?: AnalyticsAnswer;
}

type AnalyticsStrings = ReturnType<typeof useI18n>["t"]["analytics"];
type DomainKey = "operations" | "billing" | "hr" | "patients" | "doctors" | "inventory";

const DOMAIN_META: Record<DomainKey, { color: string; icon: React.ElementType }> = {
  operations: { color: "#2563eb", icon: Activity },
  billing: { color: "#0d9488", icon: Wallet },
  hr: { color: "#8b5cf6", icon: Users },
  patients: { color: "#ec4899", icon: HeartPulse },
  doctors: { color: "#f59e0b", icon: Stethoscope },
  inventory: { color: "#06b6d4", icon: Package },
};
const DOMAIN_ORDER: DomainKey[] = ["operations", "billing", "hr", "patients", "doctors", "inventory"];
const NEW_DOMAINS = new Set<DomainKey>(["patients", "doctors", "inventory"]);

function decisionLabel(decision: string, a: AnalyticsStrings): string {
  if (decision === "answered") return a.decisionAnswered;
  if (decision === "blocked") return a.decisionBlocked;
  return a.decisionNoData;
}

/** Gradient AI avatar with a soft glow — the assistant's identity mark. */
function AiAvatar({ size = "md" }: { size?: "sm" | "md" }) {
  const dim = size === "sm" ? "h-8 w-8" : "h-10 w-10";
  return (
    <span className={cn("relative inline-flex shrink-0 items-center justify-center", dim)}>
      <span className="absolute inset-0 rounded-xl bg-gradient-to-br from-blue-500 via-violet-500 to-teal-400 opacity-20 blur-[6px]" />
      <span className="relative flex h-full w-full items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 via-violet-500 to-teal-400 text-white shadow-sm">
        <Sparkles className={size === "sm" ? "h-4 w-4" : "h-5 w-5"} aria-hidden />
      </span>
    </span>
  );
}

export function AskAiPanel() {
  const { t, isHindi } = useI18n();
  const a = t.analytics;
  const c = a.chat;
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
      requestAnimationFrame(() =>
        scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight }),
      );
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

  // Starter prompts, tagged by the domain they showcase (incl. the 3 new ones).
  const suggestions: { q: string; domain: DomainKey | "mix" }[] = [
    { q: a.s4, domain: "mix" },
    { q: c.qAge, domain: "patients" },
    { q: c.qSpecialty, domain: "doctors" },
    { q: c.qLowStock, domain: "inventory" },
    { q: a.s1, domain: "operations" },
    { q: a.s2, domain: "billing" },
    { q: a.s3, domain: "hr" },
    { q: c.qExpiry, domain: "inventory" },
  ];

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_300px] animate-fade-in">
      <div className="space-y-4">
        {/* ── Connected data sources strip ── */}
        <Card className="overflow-hidden">
          <CardContent className="flex flex-wrap items-center gap-x-4 gap-y-3 p-4">
            <div className="flex items-center gap-2 text-xs font-semibold text-muted-foreground">
              <Database className="h-4 w-4 text-primary" aria-hidden />
              {c.scopeTitle}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {DOMAIN_ORDER.map((key) => {
                const meta = DOMAIN_META[key];
                return (
                  <span
                    key={key}
                    className="group relative inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors"
                    style={{ borderColor: `${meta.color}40` }}
                  >
                    <meta.icon className="h-3.5 w-3.5" style={{ color: meta.color }} aria-hidden />
                    {c.domains[key]}
                    {NEW_DOMAINS.has(key) && (
                      <span className="ml-0.5 rounded-full bg-gradient-to-r from-blue-500 to-violet-500 px-1.5 py-px text-[9px] font-bold uppercase tracking-wide text-white">
                        {c.newBadge}
                      </span>
                    )}
                  </span>
                );
              })}
            </div>
          </CardContent>
        </Card>

        {/* ── Chat column ── */}
        <Card className="flex h-[60vh] flex-col overflow-hidden">
          {/* AI identity header */}
          <div className="flex items-center justify-between gap-3 border-b bg-gradient-to-r from-primary/[0.06] to-transparent px-4 py-3">
            <div className="flex items-center gap-3">
              <AiAvatar />
              <div>
                <p className="flex items-center gap-1.5 text-sm font-semibold">
                  {c.assistantName}
                  <span className="inline-flex items-center gap-1 rounded-full bg-green-100 px-1.5 py-px text-[10px] font-bold text-green-700">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-green-500" />
                    {c.online}
                  </span>
                </p>
                <p className="text-[11px] text-muted-foreground">{c.tagline}</p>
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              {speech.ttsSupported && (
                <Button
                  variant={voiceOn ? "default" : "ghost"}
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
              {messages.length > 0 && (
                <Button variant="ghost" size="sm" onClick={() => setMessages([])}>
                  <Trash2 className="mr-1 h-4 w-4" aria-hidden /> {a.clear}
                </Button>
              )}
            </div>
          </div>

          <CardContent className="flex flex-1 flex-col gap-3 overflow-hidden p-4">
            <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto pr-1">
              {messages.length === 0 && (
                <div className="flex h-full flex-col items-center justify-center text-center">
                  <div className="relative mb-4">
                    <span className="absolute inset-0 animate-pulse rounded-full bg-gradient-to-br from-blue-400 via-violet-400 to-teal-300 opacity-30 blur-2xl" />
                    <span className="relative flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-500 via-violet-500 to-teal-400 text-white shadow-lg">
                      <Sparkles className="h-8 w-8" aria-hidden />
                    </span>
                  </div>
                  <p className="text-base font-semibold text-foreground">{a.emptyTitle}</p>
                  <p className="mt-1 max-w-sm text-sm text-muted-foreground">{a.emptyBody}</p>

                  <p className="mt-6 mb-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {c.suggestTitle}
                  </p>
                  <div className="flex max-w-lg flex-wrap justify-center gap-2">
                    {suggestions.map((s) => {
                      const color = s.domain === "mix" ? "#6366f1" : DOMAIN_META[s.domain].color;
                      return (
                        <button
                          key={s.q}
                          onClick={() => submit(s.q)}
                          className="group inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1.5 text-xs text-foreground shadow-sm transition-all hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md"
                        >
                          <span
                            className="h-2 w-2 shrink-0 rounded-full"
                            style={{ backgroundColor: color }}
                          />
                          {s.q}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {messages.map((m, i) =>
                m.role === "user" ? (
                  <div key={i} className="flex justify-end">
                    <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-gradient-to-br from-blue-600 to-violet-600 px-4 py-2 text-sm text-white shadow-sm">
                      {m.content}
                    </div>
                  </div>
                ) : (
                  <AssistantBubble key={i} message={m} a={a} isHindi={isHindi} onAsk={submit} />
                ),
              )}

              {ask.isPending && (
                <div className="flex items-start gap-2.5">
                  <AiAvatar size="sm" />
                  <div className="flex items-center gap-1.5 rounded-2xl rounded-bl-sm bg-muted px-4 py-3">
                    <span className="h-2 w-2 animate-pulse-dot rounded-full bg-primary [animation-delay:0ms]" />
                    <span className="h-2 w-2 animate-pulse-dot rounded-full bg-primary [animation-delay:200ms]" />
                    <span className="h-2 w-2 animate-pulse-dot rounded-full bg-primary [animation-delay:400ms]" />
                  </div>
                </div>
              )}
            </div>

            {error && <p className="text-sm text-destructive">{error}</p>}

            {/* ── Glowing composer ── */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                submit(input);
              }}
              className="rounded-2xl bg-gradient-to-r from-blue-500/40 via-violet-500/40 to-teal-400/40 p-[1.5px] shadow-sm transition-all focus-within:from-blue-500 focus-within:via-violet-500 focus-within:to-teal-400"
            >
              <div className="flex items-center gap-2 rounded-[14px] bg-card px-2 py-1.5">
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder={speech.listening ? a.listening : a.placeholder}
                  aria-label={a.placeholder}
                  className="flex-1 bg-transparent px-2 py-1.5 text-sm outline-none placeholder:text-muted-foreground"
                />
                {speech.sttSupported && (
                  <Button
                    type="button"
                    size="icon"
                    variant={speech.listening ? "default" : "ghost"}
                    aria-pressed={speech.listening}
                    title={a.speakQuestion}
                    className="h-9 w-9 rounded-xl"
                    onClick={() => {
                      if (speech.listening) {
                        speech.stopListening();
                      } else {
                        // Spoken question → straight into the pipeline.
                        speech.startListening((transcript) => submit(transcript));
                      }
                    }}
                  >
                    <Mic
                      className={cn("h-4 w-4", speech.listening && "animate-pulse")}
                      aria-hidden
                    />
                    <span className="sr-only">{a.speakQuestion}</span>
                  </Button>
                )}
                <Button
                  type="submit"
                  size="icon"
                  disabled={ask.isPending || !input.trim()}
                  className="h-9 w-9 rounded-xl bg-gradient-to-br from-blue-600 to-violet-600 hover:from-blue-500 hover:to-violet-500"
                >
                  {ask.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  ) : (
                    <Send className="h-4 w-4" aria-hidden />
                  )}
                  <span className="sr-only">{a.send}</span>
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>

      {/* ── Side rail: certified metrics + recent audit ── */}
      <div className="space-y-4">
        <Card className="overflow-hidden">
          <div className="flex items-center gap-2 border-b bg-gradient-to-r from-primary/[0.06] to-transparent px-4 py-2.5">
            <ShieldCheck className="h-4 w-4 text-primary" aria-hidden />
            <div>
              <p className="text-sm font-semibold">{a.metricsTitle}</p>
              <p className="text-[11px] text-muted-foreground">{a.metricsSubtitle}</p>
            </div>
          </div>
          <CardContent className="p-3">
            <div className="max-h-56 space-y-1 overflow-y-auto pr-1">
              {(metrics.data ?? []).map((m) => {
                const meta = DOMAIN_META[m.domain as DomainKey];
                return (
                  <div
                    key={`${m.domain}.${m.key}`}
                    className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs transition-colors hover:bg-muted/60"
                  >
                    <span
                      className="h-2 w-2 shrink-0 rounded-full"
                      style={{ backgroundColor: meta?.color ?? "#94a3b8" }}
                    />
                    <span className="flex-1 font-medium">{isHindi ? m.label_hi : m.label_en}</span>
                    <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
                      {m.domain}
                    </span>
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <Card className="overflow-hidden">
          <div className="border-b bg-gradient-to-r from-primary/[0.06] to-transparent px-4 py-2.5">
            <p className="text-sm font-semibold">{a.auditTitle}</p>
            <p className="text-[11px] text-muted-foreground">{a.auditSubtitle}</p>
          </div>
          <CardContent className="p-3">
            <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
              {(audit.data ?? []).length === 0 && (
                <p className="px-1 text-xs text-muted-foreground">{a.auditEmpty}</p>
              )}
              {(audit.data ?? []).map((row) => (
                <div key={row.id} className="rounded-lg px-2 py-1.5 text-[11px] leading-tight hover:bg-muted/60">
                  <span className="font-medium text-muted-foreground">
                    {decisionLabel(row.decision, a)}
                  </span>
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

function AssistantBubble({
  message,
  a,
  isHindi,
  onAsk,
}: {
  message: ChatMessage;
  a: AnalyticsStrings;
  isHindi: boolean;
  onAsk: (question: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const meta = message.meta;
  const c = a.chat;

  return (
    <div className="flex items-start gap-2.5">
      <AiAvatar size="sm" />
      <div className="max-w-[88%] space-y-2 rounded-2xl rounded-bl-sm border bg-card px-4 py-3 text-sm shadow-sm">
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
            {meta.decision === "answered" && meta.certified && (
              <span className="inline-flex items-center gap-1 rounded-full bg-green-100 px-2 py-0.5 text-[11px] font-semibold text-green-700">
                <BadgeCheck className="h-3.5 w-3.5" aria-hidden /> {a.certified}
              </span>
            )}
            {meta.decision === "answered" && !meta.certified && (
              <Badge variant="outline">{a.uncertified}</Badge>
            )}
            <Badge variant={meta.route === "planner" ? "default" : "secondary"}>
              {meta.route === "planner" ? a.planner : a.fast}
            </Badge>
            {meta.domains.map((d) => {
              const dm = DOMAIN_META[d as DomainKey];
              const label = c.domains[d as DomainKey] ?? d;
              return (
                <span
                  key={d}
                  className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium"
                  style={{ borderColor: `${dm?.color ?? "#94a3b8"}40`, color: dm?.color }}
                >
                  {dm && <dm.icon className="h-3 w-3" aria-hidden />}
                  {label}
                </span>
              );
            })}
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
              <div className="mt-2 space-y-2 rounded-lg bg-muted/60 p-2.5 text-[11px]">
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
                    <pre className="overflow-x-auto whitespace-pre-wrap rounded bg-background p-2 font-mono text-[10px]">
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
