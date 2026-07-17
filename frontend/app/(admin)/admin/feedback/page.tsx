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
  feedback360Api,
  feedbackApi,
  feedbackGraphApi,
  hrApi,
  type DepartmentAggregateRow,
  type FeedbackEventType,
  type FeedbackInstrumentType,
  type FeedbackScaleType,
  type FeedbackTemplateItem,
  type RaterRelation,
  type SlateListItem,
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

// ── Service graph tab (Phase 3) ───────────────────────────────────────────────

function GraphTab() {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.graph;

  const { data: edges = [], isLoading } = useQuery({
    queryKey: ["feedback", "service-edges"],
    queryFn: feedbackGraphApi.listEdges,
  });
  const { data: departments = [] } = useQuery({
    queryKey: ["feedback", "departments"],
    queryFn: () => hrApi.listDepartments(),
  });
  const { data: templates = [] } = useQuery({
    queryKey: ["feedback", "templates"],
    queryFn: feedbackApi.listTemplates,
  });

  const [form, setForm] = useState({ provider: "", consumer: "", template: "", cadence: "30" });

  const deptName = (id: string) =>
    departments.find((d) => d.id === id)?.name_en ?? id.slice(0, 8);

  const createMutation = useMutation({
    mutationFn: () =>
      feedbackGraphApi.createEdge({
        provider_department_id: form.provider,
        consumer_department_id: form.consumer,
        template_id: form.template,
        cadence_days: Number(form.cadence) || 30,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["feedback", "service-edges"] });
      setForm({ provider: "", consumer: "", template: "", cadence: "30" });
      toast({ title: L.created });
    },
    onError: errorToast,
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      feedbackGraphApi.updateEdge(id, { is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["feedback", "service-edges"] }),
    onError: errorToast,
  });

  const deptSelect = (
    value: string,
    onChange: (v: string) => void,
    placeholder: string,
  ) => (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger><SelectValue placeholder={placeholder} /></SelectTrigger>
      <SelectContent>
        {departments.map((d) => (
          <SelectItem key={d.id} value={d.id}>{d.name_en}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {deptSelect(form.provider, (v) => setForm({ ...form, provider: v }), L.provider)}
          {deptSelect(form.consumer, (v) => setForm({ ...form, consumer: v }), L.consumer)}
          <Select value={form.template} onValueChange={(v) => setForm({ ...form, template: v })}>
            <SelectTrigger><SelectValue placeholder={L.template} /></SelectTrigger>
            <SelectContent>
              {/* Server requires a published scorecard template — offer only those. */}
              {templates
                .filter((tpl) => tpl.status === "published" && tpl.instrument_type === "scorecard")
                .map((tpl) => (
                  <SelectItem key={tpl.id} value={tpl.id}>
                    {tpl.code} · v{tpl.version}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
          <Input
            type="number"
            min={1}
            value={form.cadence}
            onChange={(e) => setForm({ ...form, cadence: e.target.value })}
            placeholder={L.cadence}
          />
          <Button
            onClick={() => createMutation.mutate()}
            disabled={
              createMutation.isPending || !form.provider || !form.consumer || !form.template
            }
          >
            <Plus className="h-4 w-4 mr-1" aria-hidden />{L.create}
          </Button>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : edges.length === 0 ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{L.empty}</p>
      ) : (
        <div className="space-y-2">
          {edges.map((edge) => (
            <Card key={edge.id}>
              <CardContent className="p-3 flex flex-wrap items-center gap-3">
                <Badge variant="secondary" className="text-xs">
                  {deptName(edge.provider_department_id)} ← {deptName(edge.consumer_department_id)}
                </Badge>
                <span className="text-xs text-muted-foreground">
                  {L.cadence}: {edge.cadence_days} · {L.lastRun}:{" "}
                  {edge.last_run_at ? formatDateTime(edge.last_run_at) : L.never}
                </span>
                <Button
                  size="sm"
                  variant={edge.is_active ? "outline" : "secondary"}
                  onClick={() =>
                    toggleMutation.mutate({ id: edge.id, is_active: !edge.is_active })
                  }
                  disabled={toggleMutation.isPending}
                  aria-pressed={edge.is_active}
                >
                  {L.active}: {edge.is_active ? "✓" : "✕"}
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Pulse & scorecards tab (Phase 3, k-anonymous) ─────────────────────────────

function AggregateTable({ title, rows }: { title: string; rows: DepartmentAggregateRow[] }) {
  const { t } = useI18n();
  const L = t.feedbackAdmin.insights;
  return (
    <Card>
      <CardContent className="p-4">
        <p className="font-semibold text-sm mb-3">{title}</p>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground py-4 text-center">{L.empty}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-muted-foreground border-b">
                  <th className="py-2 pr-3">{L.department}</th>
                  <th className="py-2 pr-3">{L.responses}</th>
                  <th className="py-2 pr-3">{L.avgScore}</th>
                  <th className="py-2">{L.enps}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.department_id} className="border-b last:border-0">
                    <td className="py-2 pr-3 font-medium">{row.department_name}</td>
                    <td className="py-2 pr-3">{row.responses}</td>
                    {row.suppressed ? (
                      <td className="py-2" colSpan={2}>
                        <Badge variant="outline" className="text-xs">{L.suppressed}</Badge>
                      </td>
                    ) : (
                      <>
                        <td className="py-2 pr-3">{row.avg_score ?? "—"}</td>
                        <td className="py-2">{row.enps ?? "—"}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function InsightsTab() {
  const { t } = useI18n();
  const L = t.feedbackAdmin.insights;

  const { data: pulse = [], isLoading: pulseLoading } = useQuery({
    queryKey: ["feedback", "pulse-summary"],
    queryFn: () => feedbackGraphApi.pulseSummary(),
    refetchInterval: 60_000,
  });
  const { data: scorecards = [], isLoading: scLoading } = useQuery({
    queryKey: ["feedback", "scorecard-summary"],
    queryFn: () => feedbackGraphApi.scorecardSummary(),
    refetchInterval: 60_000,
  });

  if (pulseLoading || scLoading) return <Skeleton className="h-64 rounded-xl" />;

  return (
    <div className="grid gap-4 lg:grid-cols-2 items-start">
      <AggregateTable title={L.pulseTitle} rows={pulse} />
      <AggregateTable title={L.scorecardTitle} rows={scorecards} />
    </div>
  );
}

// ── 360 reviews tab (Phase 4) ─────────────────────────────────────────────────

const RELATIONS: RaterRelation[] = ["self", "manager", "peer", "upward", "cross_department"];

function SlateRow({ slate }: { slate: SlateListItem }) {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.reviews;

  const { data: employees } = useQuery({
    queryKey: ["feedback", "hr-employees"],
    queryFn: () => hrApi.listEmployees({ size: 200 }),
  });
  const { data: detail } = useQuery({
    queryKey: ["feedback", "slate", slate.id],
    queryFn: () => feedback360Api.getSlate(slate.id),
    enabled: slate.status === "draft" || slate.synthesis_status === "pending",
  });

  const [raterId, setRaterId] = useState("");
  const [relation, setRelation] = useState<RaterRelation>("peer");

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["feedback", "slates"] });
    qc.invalidateQueries({ queryKey: ["feedback", "slate", slate.id] });
  };

  const addRaterMutation = useMutation({
    mutationFn: () =>
      feedback360Api.addRater(slate.id, { rater_employee_id: raterId, relation }),
    onSuccess: () => {
      invalidate();
      setRaterId("");
      toast({ title: L.raterAdded });
    },
    onError: errorToast,
  });
  const approveMutation = useMutation({
    mutationFn: () => feedback360Api.approve(slate.id),
    onSuccess: () => {
      invalidate();
      toast({ title: L.approved });
    },
    onError: errorToast,
  });
  const draftMutation = useMutation({
    mutationFn: () => feedback360Api.draftSynthesis(slate.id),
    onSuccess: () => {
      invalidate();
      toast({ title: L.synthesisDrafted });
    },
    onError: errorToast,
  });
  const decideMutation = useMutation({
    mutationFn: (accept: boolean) => feedback360Api.decideSynthesis(slate.id, accept),
    onSuccess: invalidate,
    onError: errorToast,
  });

  return (
    <Card>
      <CardContent className="p-3 space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm font-medium flex-1 min-w-40">{slate.subject_name}</span>
          <Badge
            variant={slate.status === "approved" ? "success" : "secondary"}
            className="text-xs"
          >
            {L.status[slate.status as keyof typeof L.status] ?? slate.status}
          </Badge>
          <span className="text-xs text-muted-foreground">
            {slate.completed_count}/{slate.rater_count} {L.progress}
          </span>
          {slate.status === "draft" && (
            <Button
              size="sm"
              onClick={() => approveMutation.mutate()}
              disabled={approveMutation.isPending || slate.rater_count === 0}
            >
              {L.approve}
            </Button>
          )}
          {slate.status === "approved" && slate.synthesis_status === "none" && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => draftMutation.mutate()}
              disabled={draftMutation.isPending}
            >
              {L.draftSynthesis}
            </Button>
          )}
        </div>

        {slate.status === "draft" && (
          <div className="flex flex-wrap items-center gap-2">
            <Select value={raterId} onValueChange={setRaterId}>
              <SelectTrigger className="h-8 w-52 text-xs">
                <SelectValue placeholder={L.addRater} />
              </SelectTrigger>
              <SelectContent>
                {(employees?.items ?? []).map((e) => (
                  <SelectItem key={e.id} value={e.id} className="text-xs">
                    {e.full_name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={relation} onValueChange={(v) => setRelation(v as RaterRelation)}>
              <SelectTrigger className="h-8 w-40 text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                {RELATIONS.map((r) => (
                  <SelectItem key={r} value={r} className="text-xs">
                    {t.feedbackAdmin.reviews.relations[r]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              size="sm"
              variant="outline"
              onClick={() => addRaterMutation.mutate()}
              disabled={!raterId || addRaterMutation.isPending}
            >
              <Plus className="h-3 w-3" aria-hidden />
            </Button>
            {detail && detail.raters.length > 0 && (
              <span className="text-xs text-muted-foreground">
                {detail.raters
                  .map((r) => `${r.rater_name} (${t.feedbackAdmin.reviews.relations[
                    r.relation as RaterRelation
                  ] ?? r.relation})`)
                  .join(" · ")}
              </span>
            )}
          </div>
        )}

        {/* HITL gate: the pending AI draft is reviewed HERE, never shown
            to the subject until accepted. */}
        {slate.synthesis_status === "pending" && detail?.synthesis_draft && (
          <div className="rounded-xl border border-amber-300 bg-amber-50/60 p-3 space-y-2">
            <p className="text-[11px] font-semibold text-amber-800">
              {L.synthesisPending}
            </p>
            <p className="text-sm whitespace-pre-wrap">{detail.synthesis_draft}</p>
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() => decideMutation.mutate(true)}
                disabled={decideMutation.isPending}
              >
                {L.acceptSynthesis}
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => decideMutation.mutate(false)}
                disabled={decideMutation.isPending}
              >
                {L.rejectSynthesis}
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function ReviewsTab() {
  const { t } = useI18n();
  const { toast } = useToast();
  const errorToast = useApiErrorToast();
  const qc = useQueryClient();
  const L = t.feedbackAdmin.reviews;

  const { data: slates = [], isLoading } = useQuery({
    queryKey: ["feedback", "slates"],
    queryFn: feedback360Api.listSlates,
  });
  const { data: employees } = useQuery({
    queryKey: ["feedback", "hr-employees"],
    queryFn: () => hrApi.listEmployees({ size: 200 }),
  });
  const { data: templates = [] } = useQuery({
    queryKey: ["feedback", "templates"],
    queryFn: feedbackApi.listTemplates,
  });

  const [form, setForm] = useState({ subject: "", template: "" });

  const createMutation = useMutation({
    mutationFn: () =>
      feedback360Api.createSlate({
        subject_employee_id: form.subject,
        template_id: form.template,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["feedback", "slates"] });
      setForm({ subject: "", template: "" });
      toast({ title: L.created });
    },
    onError: errorToast,
  });

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 grid gap-3 sm:grid-cols-3">
          <Select value={form.subject} onValueChange={(v) => setForm({ ...form, subject: v })}>
            <SelectTrigger><SelectValue placeholder={L.subject} /></SelectTrigger>
            <SelectContent>
              {(employees?.items ?? []).map((e) => (
                <SelectItem key={e.id} value={e.id}>{e.full_name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={form.template} onValueChange={(v) => setForm({ ...form, template: v })}>
            <SelectTrigger><SelectValue placeholder={L.template} /></SelectTrigger>
            <SelectContent>
              {templates
                .filter((tpl) => tpl.status === "published" && tpl.instrument_type === "three_sixty")
                .map((tpl) => (
                  <SelectItem key={tpl.id} value={tpl.id}>
                    {tpl.code} · v{tpl.version}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
          <Button
            onClick={() => createMutation.mutate()}
            disabled={createMutation.isPending || !form.subject || !form.template}
          >
            <Plus className="h-4 w-4 mr-1" aria-hidden />{L.create}
          </Button>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : slates.length === 0 ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{L.empty}</p>
      ) : (
        <div className="space-y-2">
          {slates.map((slate) => <SlateRow key={slate.id} slate={slate} />)}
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

type Tab =
  | "questions" | "templates" | "triggers" | "invitations"
  | "graph" | "insights" | "reviews";

function FeedbackBuilderInner() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("questions");

  const TABS: { key: Tab; label: string }[] = [
    { key: "questions", label: t.feedbackAdmin.tabs.questions },
    { key: "templates", label: t.feedbackAdmin.tabs.templates },
    { key: "triggers", label: t.feedbackAdmin.tabs.triggers },
    { key: "invitations", label: t.feedbackAdmin.tabs.invitations },
    { key: "graph", label: t.feedbackAdmin.tabs.graph },
    { key: "insights", label: t.feedbackAdmin.tabs.insights },
    { key: "reviews", label: t.feedbackAdmin.tabs.reviews },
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
      {tab === "graph" && <GraphTab />}
      {tab === "insights" && <InsightsTab />}
      {tab === "reviews" && <ReviewsTab />}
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
