"use client";

/**
 * Admin survey-builder — feedback ecosystem Phase 0.
 *
 * Minimal authoring surface for the shared feedback engine: bilingual
 * question bank, template assembly + publish (the i18n-parity gate is
 * server-side — its 422 message is surfaced verbatim in the error toast),
 * data-driven trigger rules, and a read-only recent-invitations panel.
 *
 * Route: /admin/feedback — grievance sub-portal group, `admin` role only.
 * Backend: routers/feedback.py (`/api/feedback/admin/*`).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, Plus, Send } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  feedbackApi,
  type FeedbackEventType,
  type FeedbackInstrumentType,
  type FeedbackScaleType,
  type FeedbackTemplateItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/lib/hooks/useToast";
import { formatDateTime } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const SCALE_TYPES: FeedbackScaleType[] = ["likert5", "nps", "yes_no", "text", "tags"];
const INSTRUMENT_TYPES: FeedbackInstrumentType[] = [
  "micro", "opd", "ipd", "pulse", "three_sixty", "scorecard",
];
const EVENT_TYPES: FeedbackEventType[] = [
  "appointment_completed", "encounter_closed", "discharge_completed",
  "grievance_resolved", "manual",
];

const TEMPLATE_STATUS_VARIANT: Record<string, "secondary" | "success" | "outline"> = {
  draft: "secondary",
  published: "success",
  retired: "outline",
};

/** Surface the backend's message (e.g. the publish parity gate naming the
 *  offending question codes) instead of a generic failure line. */
function useApiErrorToast() {
  const { toast } = useToast();
  const { t } = useI18n();
  return (error: unknown) =>
    toast({
      title: error instanceof Error && error.message ? error.message : t.errors.generic,
      variant: "destructive",
    });
}

// ── Questions tab ─────────────────────────────────────────────────────────────

function QuestionsTab() {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.questions;

  const { data = [], isLoading } = useQuery({
    queryKey: ["feedback", "questions"],
    queryFn: feedbackApi.listQuestions,
  });

  const [form, setForm] = useState({
    code: "", text_en: "", text_hi: "", scale_type: "likert5" as FeedbackScaleType, domain: "",
  });

  const createMutation = useMutation({
    mutationFn: () =>
      feedbackApi.createQuestion({
        code: form.code,
        text_en: form.text_en,
        text_hi: form.text_hi || null,
        scale_type: form.scale_type,
        domain: form.domain || null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["feedback", "questions"] });
      setForm({ code: "", text_en: "", text_hi: "", scale_type: "likert5", domain: "" });
      toast({ title: L.created });
    },
    onError: errorToast,
  });

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Input
            placeholder={L.code}
            value={form.code}
            onChange={(e) => setForm({ ...form, code: e.target.value })}
          />
          <Input
            placeholder={L.textEn}
            value={form.text_en}
            onChange={(e) => setForm({ ...form, text_en: e.target.value })}
          />
          <Input
            placeholder={L.textHi}
            value={form.text_hi}
            onChange={(e) => setForm({ ...form, text_hi: e.target.value })}
          />
          <Select
            value={form.scale_type}
            onValueChange={(v) => setForm({ ...form, scale_type: v as FeedbackScaleType })}
          >
            <SelectTrigger><SelectValue placeholder={L.scale} /></SelectTrigger>
            <SelectContent>
              {SCALE_TYPES.map((s) => (
                <SelectItem key={s} value={s}>{s}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            onClick={() => createMutation.mutate()}
            disabled={createMutation.isPending || !form.code || !form.text_en}
          >
            <Plus className="h-4 w-4 mr-1" aria-hidden />{L.create}
          </Button>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : data.length === 0 ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{L.empty}</p>
      ) : (
        <div className="space-y-2">
          {data.map((q) => (
            <Card key={q.id}>
              <CardContent className="p-3 flex flex-wrap items-center gap-3">
                <Badge variant="outline" className="font-mono text-xs">
                  {q.code} · v{q.version}
                </Badge>
                <span className="text-sm flex-1 min-w-48">{q.text_en}</span>
                {/* Missing Hindi is the publish-gate blocker — make it loud. */}
                {q.text_hi ? (
                  <span className="text-sm text-muted-foreground flex-1 min-w-48">{q.text_hi}</span>
                ) : (
                  <Badge variant="warning" className="text-xs">hi ✕</Badge>
                )}
                <Badge variant="secondary" className="text-xs">{q.scale_type}</Badge>
                {!q.is_active && (
                  <Badge variant="outline" className="text-xs">{L.inactive}</Badge>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Templates tab ─────────────────────────────────────────────────────────────

function TemplateRow({ template }: { template: FeedbackTemplateItem }) {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.templates;

  const { data: questions = [] } = useQuery({
    queryKey: ["feedback", "questions"],
    queryFn: feedbackApi.listQuestions,
  });
  const [attachId, setAttachId] = useState("");
  // Journey/drill-down module tag (Phase 2): blank = core question (always
  // shown); "drilldown" = shown only after a low rating; other tags (icu,
  // ot, emergency_admission, wait_time) = shown when the journey selects them.
  const [attachModule, setAttachModule] = useState("");

  const invalidate = () => qc.invalidateQueries({ queryKey: ["feedback", "templates"] });

  const attachMutation = useMutation({
    mutationFn: () =>
      feedbackApi.attachQuestion(template.id, {
        question_id: attachId,
        module: attachModule.trim() || null,
      }),
    onSuccess: () => {
      invalidate();
      setAttachId("");
      setAttachModule("");
      toast({ title: L.attached });
    },
    onError: errorToast,
  });

  const publishMutation = useMutation({
    mutationFn: () => feedbackApi.publishTemplate(template.id),
    onSuccess: () => {
      invalidate();
      toast({ title: L.published });
    },
    onError: errorToast,
  });

  return (
    <Card>
      <CardContent className="p-3 flex flex-wrap items-center gap-3">
      <Badge variant="outline" className="font-mono text-xs">
          {template.code} · v{template.version}
        </Badge>
        <span className="text-sm font-medium flex-1 min-w-40">{template.name_en}</span>
        <Badge variant="secondary" className="text-xs">{template.instrument_type}</Badge>
        <span className="text-xs text-muted-foreground">
          {L.questionCount}: {template.question_count}
        </span>
        <Badge variant={TEMPLATE_STATUS_VARIANT[template.status]} className="text-xs">
          {t.feedbackAdmin.templates.status[template.status]}
        </Badge>
        {template.status === "draft" && (
          <div className="flex items-center gap-2">
            <Select value={attachId} onValueChange={setAttachId}>
              <SelectTrigger className="h-8 w-52 text-xs">
                <SelectValue placeholder={L.attach} />
              </SelectTrigger>
              <SelectContent>
                {questions
                  .filter((q) => q.is_active)
                  .map((q) => (
                    <SelectItem key={q.id} value={q.id} className="text-xs">
                      {q.code} · v{q.version}
                    </SelectItem>
                  ))}
              </SelectContent>
            </Select>
            <Input
              value={attachModule}
              onChange={(e) => setAttachModule(e.target.value)}
              placeholder={L.module}
              className="h-8 w-32 text-xs"
            />
            <Button
              size="sm"
              variant="outline"
              onClick={() => attachMutation.mutate()}
              disabled={!attachId || attachMutation.isPending}
            >
              <Plus className="h-3 w-3" aria-hidden />
            </Button>
            <Button
              size="sm"
              onClick={() => publishMutation.mutate()}
              disabled={publishMutation.isPending}
            >
              <Send className="h-3 w-3 mr-1" aria-hidden />{L.publish}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function TemplatesTab() {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.templates;

  const { data = [], isLoading } = useQuery({
    queryKey: ["feedback", "templates"],
    queryFn: feedbackApi.listTemplates,
  });

  const [form, setForm] = useState({
    code: "", name_en: "", name_hi: "", instrument_type: "micro" as FeedbackInstrumentType,
  });

  const createMutation = useMutation({
    mutationFn: () =>
      feedbackApi.createTemplate({
        code: form.code,
        name_en: form.name_en,
        name_hi: form.name_hi || null,
        instrument_type: form.instrument_type,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["feedback", "templates"] });
      setForm({ code: "", name_en: "", name_hi: "", instrument_type: "micro" });
      toast({ title: L.created });
    },
    onError: errorToast,
  });

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Input
            placeholder={L.code}
            value={form.code}
            onChange={(e) => setForm({ ...form, code: e.target.value })}
          />
          <Input
            placeholder={L.nameEn}
            value={form.name_en}
            onChange={(e) => setForm({ ...form, name_en: e.target.value })}
          />
          <Input
            placeholder={L.nameHi}
            value={form.name_hi}
            onChange={(e) => setForm({ ...form, name_hi: e.target.value })}
          />
          <Select
            value={form.instrument_type}
            onValueChange={(v) => setForm({ ...form, instrument_type: v as FeedbackInstrumentType })}
          >
            <SelectTrigger><SelectValue placeholder={L.instrument} /></SelectTrigger>
            <SelectContent>
              {INSTRUMENT_TYPES.map((s) => (
                <SelectItem key={s} value={s}>{s}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            onClick={() => createMutation.mutate()}
            disabled={createMutation.isPending || !form.code || !form.name_en}
          >
            <Plus className="h-4 w-4 mr-1" aria-hidden />{L.create}
          </Button>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : data.length === 0 ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{L.empty}</p>
      ) : (
        <div className="space-y-2">
          {data.map((tpl) => <TemplateRow key={tpl.id} template={tpl} />)}
        </div>
      )}
    </div>
  );
}

// ── Trigger rules tab ─────────────────────────────────────────────────────────

function TriggersTab() {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.triggers;

  const { data: rules = [], isLoading } = useQuery({
    queryKey: ["feedback", "trigger-rules"],
    queryFn: feedbackApi.listTriggerRules,
  });
  const { data: templates = [] } = useQuery({
    queryKey: ["feedback", "templates"],
    queryFn: feedbackApi.listTemplates,
  });

  const [form, setForm] = useState({
    name: "",
    event_type: "appointment_completed" as FeedbackEventType,
    template_id: "",
  });

  const createMutation = useMutation({
    mutationFn: () => feedbackApi.createTriggerRule(form),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["feedback", "trigger-rules"] });
      setForm({ name: "", event_type: "appointment_completed", template_id: "" });
      toast({ title: L.created });
    },
    onError: errorToast,
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      feedbackApi.updateTriggerRule(id, { is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["feedback", "trigger-rules"] }),
    onError: errorToast,
  });

  const templateLabel = (id: string) => {
    const tpl = templates.find((x) => x.id === id);
    return tpl ? `${tpl.code} · v${tpl.version}` : id.slice(0, 8);
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Input
            placeholder={L.name}
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
          <Select
            value={form.event_type}
            onValueChange={(v) => setForm({ ...form, event_type: v as FeedbackEventType })}
          >
            <SelectTrigger><SelectValue placeholder={L.event} /></SelectTrigger>
            <SelectContent>
              {EVENT_TYPES.map((e) => (
                <SelectItem key={e} value={e}>{L.events[e]}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select
            value={form.template_id}
            onValueChange={(v) => setForm({ ...form, template_id: v })}
          >
            <SelectTrigger><SelectValue placeholder={L.template} /></SelectTrigger>
            <SelectContent>
              {/* Server rejects non-published templates — don't offer them. */}
              {templates
                .filter((tpl) => tpl.status === "published")
                .map((tpl) => (
                  <SelectItem key={tpl.id} value={tpl.id}>
                    {tpl.code} · v{tpl.version}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
          <Button
            onClick={() => createMutation.mutate()}
            disabled={createMutation.isPending || !form.name || !form.template_id}
          >
            <Plus className="h-4 w-4 mr-1" aria-hidden />{L.create}
          </Button>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : rules.length === 0 ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{L.empty}</p>
      ) : (
        <div className="space-y-2">
          {rules.map((rule) => (
            <Card key={rule.id}>
              <CardContent className="p-3 flex flex-wrap items-center gap-3">
                <span className="text-sm font-medium flex-1 min-w-40">{rule.name}</span>
                <Badge variant="secondary" className="text-xs">{L.events[rule.event_type]}</Badge>
                <Badge variant="outline" className="font-mono text-xs">
                  {templateLabel(rule.template_id)}
                </Badge>
                <span className="text-xs text-muted-foreground">
                  {L.delay}: {rule.delay_minutes} · {L.cap}: {rule.frequency_cap_days} · {rule.channel}
                </span>
                <Button
                  size="sm"
                  variant={rule.is_active ? "outline" : "secondary"}
                  onClick={() => toggleMutation.mutate({ id: rule.id, is_active: !rule.is_active })}
                  disabled={toggleMutation.isPending}
                  aria-pressed={rule.is_active}
                >
                  {L.active}: {rule.is_active ? "✓" : "✕"}
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Invitations tab (read-only visibility) ────────────────────────────────────

function InvitationsTab() {
  const { t } = useI18n();
  const L = t.feedbackAdmin.invitations;

  const { data = [], isLoading } = useQuery({
    queryKey: ["feedback", "invitations"],
    queryFn: feedbackApi.listInvitations,
    refetchInterval: 30_000,
  });

  if (isLoading) return <Skeleton className="h-40 rounded-xl" />;
  if (data.length === 0)
    return <p className="text-sm text-muted-foreground py-8 text-center">{L.empty}</p>;

  return (
    <div className="space-y-2">
      {data.map((inv) => (
        <Card key={inv.id}>
          <CardContent className="p-3 flex flex-wrap items-center gap-3 text-xs">
            <Badge variant="secondary">{inv.respondent_type}</Badge>
            <Badge
              variant={inv.status === "completed" ? "success" : inv.status === "expired" ? "outline" : "secondary"}
            >
              {L.status[inv.status]}
            </Badge>
            <span className="text-muted-foreground">
              {L.issuedAt}: {formatDateTime(inv.issued_at)}
            </span>
            <span className="text-muted-foreground">
              {L.expiresAt}: {formatDateTime(inv.expires_at)}
            </span>
            <Badge variant="outline">{inv.channel}</Badge>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

// ── Page shell ────────────────────────────────────────────────────────────────

type Tab = "questions" | "templates" | "triggers" | "invitations";

function FeedbackBuilderInner() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("questions");

  const TABS: { key: Tab; label: string }[] = [
    { key: "questions", label: t.feedbackAdmin.tabs.questions },
    { key: "templates", label: t.feedbackAdmin.tabs.templates },
    { key: "triggers", label: t.feedbackAdmin.tabs.triggers },
    { key: "invitations", label: t.feedbackAdmin.tabs.invitations },
  ];

  return (
    <div className="space-y-6">
      <div>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
          {t.feedbackAdmin.kicker}
        </p>
        <h1 className="text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight flex items-center gap-2">
          <ClipboardList className="h-7 w-7 text-primary" aria-hidden />
          {t.feedbackAdmin.title}
        </h1>
        <p className="text-sm sm:text-base text-muted-foreground mt-3">
          {t.feedbackAdmin.subtitle}
        </p>
      </div>

      <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit flex-wrap">
        {TABS.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cn(
              "px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap",
              tab === key
                ? "bg-background shadow-sm text-foreground"
                : "text-muted-foreground hover:text-foreground"
            )}
            aria-pressed={tab === key}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "questions" && <QuestionsTab />}
      {tab === "templates" && <TemplatesTab />}
      {tab === "triggers" && <TriggersTab />}
      {tab === "invitations" && <InvitationsTab />}
    </div>
  );
}

export default function AdminFeedbackPage() {
  return (
    <AdminGuard allow={["admin"]} portal="grievance">
      <FeedbackBuilderInner />
    </AdminGuard>
  );
}
