/**
 * MSW handlers for the feedback ecosystem admin survey-builder (Phase 0) —
 * used when NEXT_PUBLIC_USE_MSW=true so /admin/feedback works without a
 * running backend. In-memory store exercises the builder round-trip:
 * question versioning, template assembly, the i18n-parity publish gate
 * (mirrors the server's 422 message shape), and trigger-rule creation.
 */

import { http, HttpResponse } from "msw";

import type {
  ColleagueItem,
  DepartmentAggregateRow,
  FeedbackInvitationItem,
  FeedbackQuestionItem,
  FeedbackTemplateDetail,
  FeedbackTemplateItem,
  FeedbackTriggerRuleItem,
  PortalFeedbackInvitation,
  PublicSurvey,
  RecognitionItem,
  ServiceEdgeItem,
} from "@/lib/api";

let seq = 0;
const uid = () => `fb-mock-${++seq}`;

const questions: FeedbackQuestionItem[] = [
  {
    id: uid(), code: "nurse_responsiveness", version: 1,
    text_en: "How quickly did the nursing staff respond when you needed help?",
    text_hi: "जब आपको मदद चाहिए थी तो नर्सिंग स्टाफ ने कितनी जल्दी जवाब दिया?",
    scale_type: "likert5", domain: "responsiveness", population: "patient", is_active: true,
  },
  {
    id: uid(), code: "overall_nps", version: 1,
    text_en: "How likely are you to recommend Regency Healthcare to family or friends?",
    text_hi: "आप परिवार या मित्रों को रीजेंसी हेल्थकेयर की सिफारिश करने की कितनी संभावना रखते हैं?",
    scale_type: "nps", domain: "loyalty", population: "patient", is_active: true,
  },
  {
    id: uid(), code: "cleanliness_draft", version: 1,
    text_en: "Was your room kept clean during your stay?",
    text_hi: null, // exercises the publish parity gate in the mock
    scale_type: "yes_no", domain: "cleanliness", population: "patient", is_active: true,
  },
];

interface MockTemplate extends FeedbackTemplateItem {
  question_links: FeedbackTemplateDetail["questions"];
}

const templates: MockTemplate[] = [];
const rules: FeedbackTriggerRuleItem[] = [];
const invitations: FeedbackInvitationItem[] = [];
const serviceEdges: ServiceEdgeItem[] = [];
const recognitions: RecognitionItem[] = [
  {
    id: "rec-seed-1",
    from_name: "Asha Verma",
    to_name: "Ravi Gupta",
    message: "OT-3 turnaround in record time before the morning list — thank you!",
    created_at: new Date(Date.now() - 36e5).toISOString(),
  },
];

const detail = (tpl: MockTemplate): FeedbackTemplateDetail => ({
  ...tpl,
  question_count: tpl.question_links.length,
  questions: tpl.question_links,
});

export const feedbackHandlers = [
  http.get("/api/feedback/admin/questions", () => HttpResponse.json(questions)),

  http.post("/api/feedback/admin/questions", async ({ request }) => {
    const body = (await request.json()) as Partial<FeedbackQuestionItem>;
    const version =
      Math.max(0, ...questions.filter((q) => q.code === body.code).map((q) => q.version)) + 1;
    const question: FeedbackQuestionItem = {
      id: uid(),
      code: body.code ?? "q",
      version,
      text_en: body.text_en ?? "",
      text_hi: body.text_hi ?? null,
      scale_type: body.scale_type ?? "likert5",
      domain: body.domain ?? null,
      population: body.population ?? null,
      is_active: true,
    };
    questions.push(question);
    return HttpResponse.json(question, { status: 201 });
  }),

  http.get("/api/feedback/admin/templates", () =>
    HttpResponse.json(
      templates.map((tpl) => ({ ...tpl, question_count: tpl.question_links.length }))
    )
  ),

  http.post("/api/feedback/admin/templates", async ({ request }) => {
    const body = (await request.json()) as Partial<FeedbackTemplateItem>;
    const template: MockTemplate = {
      id: uid(),
      code: body.code ?? "tpl",
      version:
        Math.max(0, ...templates.filter((t) => t.code === body.code).map((t) => t.version)) + 1,
      name_en: body.name_en ?? "",
      name_hi: body.name_hi ?? null,
      instrument_type: body.instrument_type ?? "micro",
      status: "draft",
      published_at: null,
      expiry_days: 7,
      remind_after_days: 3,
      question_count: 0,
      question_links: [],
    };
    templates.push(template);
    return HttpResponse.json(template, { status: 201 });
  }),

  http.get("/api/feedback/admin/templates/:id", ({ params }) => {
    const tpl = templates.find((t) => t.id === params.id);
    return tpl
      ? HttpResponse.json(detail(tpl))
      : HttpResponse.json({ detail: "Template not found" }, { status: 404 });
  }),

  http.post("/api/feedback/admin/templates/:id/questions", async ({ params, request }) => {
    const tpl = templates.find((t) => t.id === params.id);
    if (!tpl) return HttpResponse.json({ detail: "Template not found" }, { status: 404 });
    const body = (await request.json()) as {
      question_id: string;
      sort_order?: number;
      module?: string | null;
    };
    const question = questions.find((q) => q.id === body.question_id) ?? null;
    const link = {
      id: uid(),
      question_id: body.question_id,
      sort_order: body.sort_order ?? tpl.question_links.length,
      module: body.module ?? null,
      is_required: true,
      question,
    };
    tpl.question_links.push(link);
    return HttpResponse.json(link, { status: 201 });
  }),

  http.post("/api/feedback/admin/templates/:id/publish", ({ params }) => {
    const tpl = templates.find((t) => t.id === params.id);
    if (!tpl) return HttpResponse.json({ detail: "Template not found" }, { status: 404 });
    if (tpl.question_links.length === 0)
      return HttpResponse.json(
        { detail: "Template has no questions — attach at least one before publishing" },
        { status: 422 }
      );
    if (!tpl.name_hi)
      return HttpResponse.json(
        { detail: "Hindi template name (name_hi) is required to publish" },
        { status: 422 }
      );
    const missing = tpl.question_links
      .filter((l) => !l.question?.text_hi)
      .map((l) => l.question?.code ?? l.question_id);
    if (missing.length > 0)
      return HttpResponse.json(
        { detail: `Hindi text missing for question(s): ${missing.join(", ")}` },
        { status: 422 }
      );
    tpl.status = "published";
    tpl.published_at = new Date().toISOString();
    return HttpResponse.json(detail(tpl));
  }),

  http.get("/api/feedback/admin/trigger-rules", () => HttpResponse.json(rules)),

  http.post("/api/feedback/admin/trigger-rules", async ({ request }) => {
    const body = (await request.json()) as Partial<FeedbackTriggerRuleItem>;
    const tpl = templates.find((t) => t.id === body.template_id);
    if (!tpl) return HttpResponse.json({ detail: "Template not found" }, { status: 404 });
    if (tpl.status !== "published")
      return HttpResponse.json(
        { detail: "Trigger rules require a published template" },
        { status: 422 }
      );
    const rule: FeedbackTriggerRuleItem = {
      id: uid(),
      name: body.name ?? "",
      event_type: body.event_type ?? "manual",
      template_id: tpl.id,
      delay_minutes: body.delay_minutes ?? 120,
      channel: body.channel ?? "portal",
      frequency_cap_days: body.frequency_cap_days ?? 7,
      is_active: true,
    };
    rules.push(rule);
    return HttpResponse.json(rule, { status: 201 });
  }),

  http.patch("/api/feedback/admin/trigger-rules/:id", async ({ params, request }) => {
    const rule = rules.find((r) => r.id === params.id);
    if (!rule) return HttpResponse.json({ detail: "Trigger rule not found" }, { status: 404 });
    const body = (await request.json()) as { is_active?: boolean };
    if (typeof body.is_active === "boolean") rule.is_active = body.is_active;
    return HttpResponse.json(rule);
  }),

  http.get("/api/feedback/admin/invitations", () => HttpResponse.json(invitations)),

  // ── Phase 1 — patient loop (portal card + public wizard) ────────────────

  http.get("/api/feedback/portal/invitations", () => {
    const pending: PortalFeedbackInvitation[] = [
      {
        token: "mock-survey-token",
        template_name_en: "How was your visit?",
        template_name_hi: "आपकी मुलाक़ात कैसी रही?",
        instrument_type: "micro",
        question_count: 4,
        status: "issued",
        issued_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 7 * 864e5).toISOString(),
      },
    ];
    return HttpResponse.json(pending);
  }),

  http.get("/api/feedback/invitations/:token", ({ params }) => {
    if (params.token === "mock-gone-token")
      return HttpResponse.json({ detail: "Invitation is completed" }, { status: 410 });
    if (params.token !== "mock-survey-token")
      return HttpResponse.json({ detail: "Invitation not found" }, { status: 404 });
    const survey: PublicSurvey = {
      token: "mock-survey-token",
      template_name_en: "How was your visit?",
      template_name_hi: "आपकी मुलाक़ात कैसी रही?",
      instrument_type: "micro",
      status: "issued",
      expires_at: new Date(Date.now() + 7 * 864e5).toISOString(),
      questions: [
        {
          question_id: "mq-1", sort_order: 0, is_required: true, scale_type: "likert5", module: null,
          text_en: "How would you rate your overall experience?",
          text_hi: "आप अपने समग्र अनुभव को कैसे आंकेंगे?",
        },
        {
          question_id: "mq-2", sort_order: 1, is_required: true, scale_type: "nps", module: null,
          text_en: "How likely are you to recommend us to family or friends?",
          text_hi: "आप हमें परिवार या मित्रों को सुझाने की कितनी संभावना रखते हैं?",
        },
        // Drill-down pair — the wizard splices these in after a low rating.
        {
          question_id: "mq-3", sort_order: 2, is_required: false, scale_type: "tags", module: "drilldown",
          text_en: "What went wrong?",
          text_hi: "क्या गड़बड़ हुई?",
        },
        {
          question_id: "mq-4", sort_order: 3, is_required: false, scale_type: "text", module: null,
          text_en: "Anything else you'd like to share?",
          text_hi: "कुछ और जो आप साझा करना चाहें?",
        },
      ],
    };
    return HttpResponse.json(survey);
  }),

  http.post("/api/feedback/invitations/:token/responses", ({ params }) => {
    if (params.token !== "mock-survey-token")
      return HttpResponse.json({ detail: "Invitation not found" }, { status: 404 });
    return HttpResponse.json(
      { response_id: uid(), submitted_at: new Date().toISOString() },
      { status: 201 },
    );
  }),

  // ── Phase 3 — service graph, summaries, ESS surveys + recognition ───────

  http.get("/api/feedback/admin/service-edges", () => HttpResponse.json(serviceEdges)),
  http.post("/api/feedback/admin/service-edges", async ({ request }) => {
    const body = (await request.json()) as Partial<ServiceEdgeItem>;
    const edge: ServiceEdgeItem = {
      id: uid(),
      provider_department_id: body.provider_department_id ?? "",
      consumer_department_id: body.consumer_department_id ?? "",
      template_id: body.template_id ?? "",
      cadence_days: body.cadence_days ?? 30,
      is_active: true,
      last_run_at: null,
    };
    serviceEdges.push(edge);
    return HttpResponse.json(edge, { status: 201 });
  }),
  http.patch("/api/feedback/admin/service-edges/:id", async ({ params, request }) => {
    const edge = serviceEdges.find((e) => e.id === params.id);
    if (!edge) return HttpResponse.json({ detail: "Service edge not found" }, { status: 404 });
    const body = (await request.json()) as { is_active?: boolean };
    if (typeof body.is_active === "boolean") edge.is_active = body.is_active;
    return HttpResponse.json(edge);
  }),

  http.get("/api/feedback/admin/pulse/summary", () =>
    HttpResponse.json([
      {
        department_id: "dept-nursing", department_name: "Nursing",
        responses: 14, suppressed: false, avg_score: 3.9, enps: 21,
      },
      {
        department_id: "dept-lab", department_name: "Lab & Pathology",
        responses: 3, suppressed: true, avg_score: null, enps: null,
      },
    ] satisfies DepartmentAggregateRow[]),
  ),
  http.get("/api/feedback/admin/scorecards/summary", () =>
    HttpResponse.json([
      {
        department_id: "dept-fac", department_name: "Facilities",
        responses: 9, suppressed: false, avg_score: 3.4, enps: null,
      },
    ] satisfies DepartmentAggregateRow[]),
  ),

  http.get("/api/feedback/employee/invitations", () => {
    const pending: PortalFeedbackInvitation[] = [
      {
        token: "mock-survey-token",
        template_name_en: "Fortnightly pulse",
        template_name_hi: "पाक्षिक पल्स",
        instrument_type: "pulse",
        question_count: 3,
        status: "issued",
        issued_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 7 * 864e5).toISOString(),
      },
    ];
    return HttpResponse.json(pending);
  }),
  http.get("/api/feedback/employee/colleagues", () =>
    HttpResponse.json([
      { id: "emp-1", full_name: "Asha Verma", department_name: "Nursing" },
      { id: "emp-2", full_name: "Ravi Gupta", department_name: "Facilities" },
    ] satisfies ColleagueItem[]),
  ),
  http.get("/api/feedback/employee/recognitions", () => HttpResponse.json(recognitions)),

  // ── Phase 4 — 360 subject view + doctor ops-flags & digest ──────────────

  http.get("/api/feedback/employee/my-360", () =>
    HttpResponse.json([
      {
        slate_id: "slate-1",
        status: "approved",
        relations: [
          { relation: "self", responses: 1, suppressed: false, avg_score: 4.0 },
          { relation: "manager", responses: 1, suppressed: false, avg_score: 4.5 },
          { relation: "peer", responses: 2, suppressed: true, avg_score: null },
          { relation: "upward", responses: 0, suppressed: true, avg_score: null },
          { relation: "cross_department", responses: 3, suppressed: false, avg_score: 3.7 },
        ],
        synthesis:
          "Strengths: dependable collaborator, clear escalation habits. Growth: response time on cross-team requests.",
      },
    ]),
  ),

  http.post("/api/feedback/doctor/ops-flags", async ({ request }) => {
    const body = (await request.json()) as { severity?: string; category?: string };
    const urgent = body.severity === "urgent" || body.category === "patient_safety";
    return HttpResponse.json(
      { signal_id: uid(), ticket_id: urgent ? uid() : null },
      { status: 201 },
    );
  }),

  // ── Phase 5 — leadership XM command centre ──────────────────────────────

  http.get("/api/feedback/xm/overview", () =>
    HttpResponse.json({
      days: 30, patient_nps: 24, enps: 18, ops_score: 3.6,
      invitations_sent: 220, responses: 121, response_rate: 55,
      recovery_open: 4, recovery_breached: 1,
    }),
  ),
  http.get("/api/feedback/xm/matrix", () =>
    HttpResponse.json([
      {
        department_id: "dept-nursing", department_name: "Nursing",
        pulse_avg: 3.9, pulse_suppressed: false, enps: 21,
        scorecard_avg: null, scorecard_suppressed: false,
        ops_flag_avg: 2.5, ops_flag_count: 4, patient_avg: 4.1,
      },
      {
        department_id: "dept-fac", department_name: "Facilities",
        pulse_avg: null, pulse_suppressed: true, enps: null,
        scorecard_avg: 3.4, scorecard_suppressed: false,
        ops_flag_avg: null, ops_flag_count: 0, patient_avg: null,
      },
    ]),
  ),
  http.get("/api/feedback/xm/themes", () =>
    HttpResponse.json([
      { theme: "wait_time", count: 14 },
      { theme: "communication", count: 9 },
      { theme: "grievance", count: 6 },
      { theme: "cleanliness", count: 3 },
    ]),
  ),
  http.get("/api/feedback/xm/recovery-queue", () =>
    HttpResponse.json([
      {
        ticket_id: "xmq-1", subject: "Service recovery: How was your visit?",
        status: "open", assigned: false, age_hours: 90.5, sla_breached: true,
      },
      {
        ticket_id: "xmq-2", subject: "Ops flag (urgent): patient_safety",
        status: "in_progress", assigned: true, age_hours: 6.2, sla_breached: false,
      },
    ]),
  ),

  http.get("/api/feedback/doctor/digest", () =>
    HttpResponse.json({
      days: 30,
      response_count: 18,
      nps: 42,
      specialty_nps: 31,
      domains: [
        { domain: "communication", avg_score: 4.3, n: 18 },
        { domain: "responsiveness", avg_score: 3.8, n: 17 },
        { domain: "loyalty", avg_score: 4.1, n: 18 },
      ],
      case_mix_caveat: true,
    }),
  ),
  http.post("/api/feedback/employee/recognitions", async ({ request }) => {
    const body = (await request.json()) as { to_employee_id: string; message: string };
    const item: RecognitionItem = {
      id: uid(),
      from_name: "You",
      to_name: body.to_employee_id === "emp-1" ? "Asha Verma" : "Ravi Gupta",
      message: body.message,
      created_at: new Date().toISOString(),
    };
    recognitions.unshift(item);
    return HttpResponse.json(item, { status: 201 });
  }),
];
