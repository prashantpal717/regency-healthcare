# Leadership Analytics Chatbot — System Design & Implementation Reference

**Status:** built and shipping (MVP / local substrate) · **Surface:** `/analytics` → *Ask AI* tab
**Audience:** engineers extending or operating the platform; reviewers auditing its safety properties.

Companion docs — the *why* and the *how to demo*:

- [`ai-analytics-platform-phase2-build-plan.md`](./ai-analytics-platform-phase2-build-plan.md) — the architecture proposal this implements (section numbers cited in code comments as "build plan §N" refer to it).
- [`archive/ai-analytics-platform-phase0-discovery.md`](./archive/ai-analytics-platform-phase0-discovery.md) — the discovery/gap analysis that motivated it.
- [`runbooks/ai-analytics-platform-mvp-demo-runbook.md`](./runbooks/ai-analytics-platform-mvp-demo-runbook.md) — setup, seed, rehearsed demo script.
- [`compliance.md`](./compliance.md) — DPDP / audit obligations this design satisfies.

---

## 1. What it is

A bilingual (English / Hindi) conversational analytics agent for hospital leadership. A leader asks a
plain-language question — *"Which branch has the highest bed occupancy and how does that compare to
staffing?"* — and gets back a grounded answer, a chart, and complete provenance: which domain agents ran,
which certified metric backed each number, the exact SQL executed, the tables touched, and the row count.

Three properties define the design; everything below exists to serve them:

1. **Zero hallucinated numbers.** Every figure traces to a row returned by a validated SQL query. The
   language model composes prose *around* rows it is handed; it never produces a number itself.
2. **Structural data isolation.** Each domain agent can only reach its own table allow-list. A jailbroken
   or mis-generated query cannot cross domains — the parse fails before execution, not by prompt instruction.
3. **Fail-closed data residency.** An out-of-region model provider is *structurally incapable* of running
   against real (non-synthetic) data; the guard raises rather than degrading silently.

**Scope note.** The chatbot is the *Ask AI* tab. The other three tabs on `/analytics` (Overview, Patients,
Staffing) are a separate dashboard rendered from deterministic client-side synthetic data
([`frontend/lib/analytics/demoData.ts`](../frontend/lib/analytics/demoData.ts)) and are **not** part of this
pipeline. This document covers the chatbot end-to-end.

---

## 2. System map

```
┌─ Browser ────────────────────────────────────────────────────────────────────┐
│  /analytics  (AdminGuard: leadership_analytics | admin)                       │
│    AskAiPanel.tsx  ──POST /api/analytics/ask──►                               │
│      · TanStack Query mutation      · useSpeech (Web Speech STT/TTS)          │
│      · ResultChart.tsx (shape-detected viz)  · provenance disclosure          │
└──────────────────────────────────────────────────────────────────────────────┘
                                   │
┌─ FastAPI ────────────────────────▼───────────────────────────────────────────┐
│  routers/analytics.py     transport only; maps domain errors → HTTP           │
│  dependencies.get_current_analytics_user   role gate (NOT the data boundary)  │
│                                   │                                           │
│  services/analytics_service.py    orchestration + audit write                 │
│    1. assert_inference_allowed()  ← fail-closed residency guard               │
│    2. graph.ainvoke(...)                                                      │
│    3. AnalyticsAudit row (append-only)                                        │
└───────────────────────────────────┼──────────────────────────────────────────┘
                                    │
┌─ app/analytics/  (LangGraph) ─────▼──────────────────────────────────────────┐
│                                                                              │
│   guardrail ─┬─(blocked)→ respond_blocked ──────────────────────────► END     │
│              └→ classify ─┬─(fast)────────────► query → synthesize ──► END     │
│                           └─(planner)→ plan ──► query → synthesize ──► END     │
│                                                                              │
│   query fans out to N scoped domain agents (agent.py), each:                 │
│     plan (semantic.py → certified metric | planner.py → LLM ad-hoc)          │
│       → validate (validator.py: sqlglot, SELECT-only, table allow-list)      │
│       → execute (execution.py: read-only conn, EXPLAIN dry-run, LIMIT)       │
│       → output-filter (output_filter.py: row cap + per-role redaction)       │
└──────────────────────────────────────────────────────────────────────────────┘
                                    │
                      SQLite (dev/MVP) │ Postgres (prod)   +   backend/semantic/*.yml
```

Package inventory — [`backend/app/analytics/`](../backend/app/analytics/):

| Module | Responsibility |
|---|---|
| [`graph.py`](../backend/app/analytics/graph.py) | LangGraph wiring; compiled once (`lru_cache`) |
| [`state.py`](../backend/app/analytics/state.py) | `AnalyticsState` TypedDict threaded through every node |
| [`nodes.py`](../backend/app/analytics/nodes.py) | The six node functions (`state -> partial state`) |
| [`agent.py`](../backend/app/analytics/agent.py) | One scoped, read-only domain agent (plan → validate → execute → filter) |
| [`domains.py`](../backend/app/analytics/domains.py) | `DomainConfig` registry — the allow-lists, schema grounding, keywords |
| [`semantic.py`](../backend/app/analytics/semantic.py) | Certified-metric loader + alias matcher |
| [`planner.py`](../backend/app/analytics/planner.py) | Certified-first, LLM-fallback SQL planning |
| [`validator.py`](../backend/app/analytics/validator.py) | sqlglot security gate (the isolation boundary) |
| [`execution.py`](../backend/app/analytics/execution.py) | Read-only execution, EXPLAIN dry-run, result hashing |
| [`output_filter.py`](../backend/app/analytics/output_filter.py) | Row cap + role-based column redaction |
| [`synth.py`](../backend/app/analytics/synth.py) | Grounded answer composition + deterministic insights |
| [`model_config.py`](../backend/app/analytics/model_config.py) | The single provider seam (OpenAI ⇄ Bedrock) |
| [`guards.py`](../backend/app/analytics/guards.py) | Fail-closed residency guard |
| [`errors.py`](../backend/app/analytics/errors.py) | Framework-agnostic domain errors |

---

## 3. Request lifecycle

A single `POST /api/analytics/ask` walks this path. Follow along in
[`analytics_service.ask()`](../backend/app/services/analytics_service.py) and
[`nodes.py`](../backend/app/analytics/nodes.py).

### 3.0 Transport + auth

[`routers/analytics.py`](../backend/app/routers/analytics.py) is transport only. It resolves the caller via
`get_current_analytics_user` (allows `leadership_analytics` or `admin`), pulls the correlation
`request_id` off `request.state` (set by `RequestIDMiddleware`), and maps errors:

| Exception | HTTP |
|---|---|
| `ValueError` (empty question) | 400 |
| `AnalyticsConfigError` (residency guard tripped) | 503 |

The role gate controls *reach*, not *scope*. Even an `admin` cannot pull a domain the analytics layer
has not granted — that is the validator's job (§5).

### 3.1 Residency guard (before any model or graph work)

`assert_inference_allowed()` runs first, so an unsafe configuration fails before a single token is spent:

```
is_synthetic_database(DATABASE_URL)   # APP_ENV=development  OR
                                      # ANALYTICS_SYNTHETIC_DATA=true  OR
                                      # url starts with "sqlite"
  ├─ True  → any KNOWN provider is fine (the MVP path)
  └─ False → cfg.allowed_for_real_data must be True, else raise AnalyticsConfigError
```

`allowed_for_real_data` is derived, not declared: `provider ∈ ANALYTICS_REAL_DATA_PROVIDERS` **and**
`geography == in_region`. Endpoint geography is a first-class attribute of `ModelConfig` precisely because
a Bedrock *global/CRIS* endpoint would route across regions despite an allow-listed provider name.
Unknown databases are treated as real — the safe default.

### 3.2 `guardrail` node

Two jobs, both cheap and deterministic:

- **Language detection** — Devanagari (U+0900–U+097F) anywhere in the question ⇒ `hi`, else the caller's
  declared language. Everything downstream (metric labels, insights, refusals, no-data messages) keys off this.
- **Prompt-injection screen** — six regex patterns (`ignore … instructions`, `reveal … prompt`, `you are now`,
  `DAN`, …). A hit sets `route="blocked"` / `decision="blocked"` and short-circuits to `respond_blocked`,
  which returns a bilingual refusal. The request still writes an audit row with `blocked_reason` set.

This screen is a tripwire that feeds the audit trail, **not** the security boundary — the validator is.

### 3.3 `classify` node — two-speed routing

Keyword scoring against every `DomainConfig.keywords` tuple:

- **≥ 2 domains match** → `route="planner"`, `intent="cross_domain"`, `domains=[all matched]`.
- **otherwise** → `route="fast"`, `intent="single_domain"`, `domains=[best]`. Ties and zero-match both
  resolve to registry insertion order (`operations` first).

The planner path exists only for genuinely cross-domain questions; simple lookups skip it to avoid paying
its latency and token cost.

### 3.4 `plan` node (planner path only)

Deep-Agents-style explicit todo list, in the caller's language:

```
["Query the Operations agent", "Query the HR & Workforce agent", "Synthesise the findings"]
```

This is a *transparency* artifact, surfaced in the API response (`plan[]`) and the UI's provenance
disclosure. It records the intended sequence; it does not dispatch — `query` does that.

### 3.5 `query` node — fan-out to scoped domain agents

For each domain in `state["domains"]`, `run_domain_agent(domain_key, question, role=role)`. Per agent
([`agent.py`](../backend/app/analytics/agent.py)):

```
plan(domain, question)                  # → PlanResult(items=[PlanItem, …])
for item in items:                      # up to 3 certified metrics, or 1 ad-hoc query
    validate_select(sql, domain.tables, dialect)
    run_select(validated.sql)           # EXPLAIN dry-run, then fetch
    filter_rows(rows, role=…, domain=…)
    → MetricOutput(metric_key, sql, tables, rows, columns, certified)
```

**Error repair.** On `SQLValidationError` / `SQLAlchemyError` the agent makes exactly **one** repair
attempt — and only for *ad-hoc* SQL with a live model: the structured error is fed back to the planner
(`error_hint=`), which regenerates. Certified metrics are pre-validated at load time and are never
"repaired". One failing item does not abort the others.

**Never raises.** An unanswerable or invalid question returns a `DomainResult` with empty outputs (and
`error` / `blocked_sql` populated for the audit), so the caller responds honestly with *no data* rather
than surfacing a stack trace.

The node then assembles `domain_outputs` — one entry per **(domain, metric)** pair, carrying bilingual
domain + metric labels, unit, rows, columns, and the certified flag. That tuple is the unit both the
synthesiser and the frontend chart layer consume. It also computes:

| Field | Meaning |
|---|---|
| `generated_sql` | `{"<domain>:<metric_key>" → SQL}`; rejected SQL is recorded under the bare domain key |
| `tables_touched` | sorted union across all executed queries |
| `metrics_used` / `certified` | provenance; `certified` is True only if **every** output was certified |
| `row_count`, `result_hash` | SHA-256 of the JSON-normalised rows — proves *what* was returned without storing it |
| `decision` | `answered` if any output has rows, else `no_data` |
| `suggestions` | on `no_data`: up to 6 certified-metric labels the consulted domains *can* answer |

### 3.6 `synthesize` node

Composes the answer from `domain_outputs` **only** — this node has no database access whatsoever.

- **Live path** (`OPENAI_API_KEY` set) — the model receives a system prompt that forbids inventing numbers
  and mandates a four-part shape: headline figure → supporting figures per domain/metric → `Insight:` →
  `Recommended action:`, answered in the detected language.
- **Offline path** (no key, or any LLM exception) — `_demo_synth` templates the rows deterministically:
  a per-domain bullet summary plus `_insights()`, which computes highest/lowest per numeric column and
  raises a ⚠ capacity flag when an occupancy/load metric is ≥ 85. Every number is lifted from the rows.

The fallback is a `try/except` around the live call, so an LLM outage degrades to a correct, if plainer,
answer instead of an error.

- **Empty results** → `no_data_message(language, suggestions)`: an honest bilingual refusal that states
  what *is* available ("I can answer these certified metrics: …") rather than a dead-end apology.

### 3.7 Audit write

Back in the service, one `analytics_audit` row per request — answered, blocked, or no-data — with actor,
question, route, intent, decision, blocked reason, domains, generated SQL, tables touched, row count,
result hash, metrics used, certified flag, provider, model, latency, and request id.

Currently **best-effort**: a failed write logs `analytics_audit_write_failed` and rolls back rather than
breaking the response, mirroring the existing `AuditMiddleware` convention. Hardening this into a
fail-closed, hash-chained write is P3 (§10).

---

## 4. The semantic layer — how "no hallucination" is enforced

[`backend/semantic/*.yml`](../backend/semantic/) holds **35 certified metrics** across six domains:

| Domain | Metrics | Examples |
|---|---|---|
| operations | 8 | `bed_occupancy`, `icu_occupancy`, `opd_today`, `surgery_today`, `avg_wait_time`, `er_load`, `department_load`, `active_alerts` |
| patients | 7 | `total_patients`, `gender_split`, `age_distribution`, `patients_by_branch`, `pediatric_patients`, `senior_patients`, `new_patients_30d` |
| inventory | 6 | `total_stock_units`, `low_stock_items`, `expiring_soon`, `stock_value`, `stock_by_branch`, `stock_by_category` |
| billing | 5 | `total_invoiced`, `total_collected`, `outstanding_amount`, `collections_by_branch`, `claims_settled` |
| doctors | 5 | `total_doctors`, `doctors_by_specialty`, `doctors_by_branch`, `avg_experience`, `avg_rating` |
| hr | 4 | `active_headcount`, `headcount_by_department`, `pending_leave_requests`, `staffing_by_branch` |

Each metric is a reviewed, canonical definition:

```yaml
- key: bed_occupancy
  label_en: "Bed occupancy rate"
  label_hi: "बेड अधिभोग दर"
  description: "Current bed occupancy percent per branch."
  unit: "%"
  grain: [branch]
  tables: [operations_metrics, hospitals]
  aliases: ["bed occupancy", "beds occupied", "occupancy", "bed utilisation", …]
  owner: ops_lead
  approved_by: data_governance
  version: 1
  status: certified
  sql: >-
    SELECT h.name_en AS branch, h.city AS city, m.value_current AS bed_occupancy_pct
    FROM operations_metrics m JOIN hospitals h ON h.id = m.hospital_id
    WHERE m.metric_type = 'bed_occupancy' ORDER BY m.value_current DESC
  # sql_postgres: optional dialect-specific form (see below)
```

**Load-time integrity** ([`semantic.load_metrics`](../backend/app/analytics/semantic.py), `lru_cache`d).
Only `status: certified` metrics load, and each shipped SQL form is re-run through `validate_select`
against its own domain's allow-list — the portable form parsed as `sqlite`, the optional `sql_postgres`
form parsed as `postgres`. A metric that is not a single in-scope SELECT is *excluded with a warning*
rather than crashing startup. A certified metric is therefore structurally incapable of reaching another
domain's data, on whichever engine runs it.

**Dialect portability.** `Metric.sql_for(dialect)` returns `sql_postgres` on Postgres when present, else
the portable form. `execution.current_sqlglot_dialect()` reads the live engine. This is how age-band and
date-window metrics (`julianday` vs. `AGE`) run on both dev SQLite and prod Postgres from one definition.

**Alias matching** (`match_metrics`) is deterministic and works with no LLM at all. Every alias appearing
in the lowercased question scores its metric by matched-alias length; a **shadow filter** then drops any
weaker metric whose matched alias is contained inside a stronger one — so *"icu occupancy"* does not also
drag in `bed_occupancy` via its generic `"occupancy"` alias. Multiple distinct matches all survive, capped
at `_MAX_METRICS = 3`; that is how one single-domain question aggregates across three or more tables
without a mega-join.

**Planning order** ([`planner.plan`](../backend/app/analytics/planner.py)) — the no-hallucination contract:

1. **Certified metric** → run the reviewed SQL verbatim. Deterministic, offline-capable, `certified=True`.
2. **Ad-hoc** (only when `OPENAI_API_KEY` is set) → the LLM writes SQL grounded in the domain's
   `schema_context`, under a system prompt that mandates SELECT-only, the exact table list, documented join
   keys only ("never guess a key"), aggregates for leadership questions, and the literal token `NO_QUERY`
   when the question is unanswerable. Still gated by the validator. Flagged `certified=False`.
3. **Neither** → honest no-data. Never a guess.

Because step 1 needs no model, the entire pipeline — routing, querying, synthesis, insights — runs with
no API key at all.

---

## 5. Security model — five independent layers

Each layer holds on its own; a breach of one does not cascade.

**① Role gate.** `get_current_analytics_user` — `leadership_analytics` or `admin` reach the surface. The
`leadership_analytics` role is a dedicated narrow identity on `UserRole`, not a reuse of an existing staff role.

**② Domain scoping.** Every `DomainConfig` carries a `tables` frozenset. The agent is scoped entirely by
its config; no code path lets it consult another domain's.

**③ Query validation — the structural boundary.**
[`validate_select`](../backend/app/analytics/validator.py) parses with `sqlglot` and enforces:

- exactly one statement (blocks stacked `;`-separated injection),
- the statement is an `exp.Select` (no INSERT/UPDATE/DELETE/DDL/PRAGMA/ATTACH),
- every `exp.Table` reference is in the domain allow-list — CTE names are excluded from the check since
  they are local aliases, not real tables,
- a `LIMIT` is injected when absent (`DEFAULT_MAX_ROWS = 1000`).

This is the layer that makes isolation *structural*: a jailbroken agent asked to join `employees` from the
billing domain fails at parse time, before a connection is opened. Covered by
`test_analytics_isolation.py::test_compromised_planner_cannot_exfiltrate`.

**④ Read-only execution.** [`run_select`](../backend/app/analytics/execution.py) opens a dedicated
connection, sets `PRAGMA query_only=ON` on SQLite, runs `EXPLAIN <sql>` as a dry-run so bind errors
(bad column, etc.) surface before data is fetched, then fetches at most `max_rows`. The pragma is reset in
a `finally` — it is connection-scoped and the connection returns to the pool, so leaving it on would break
the subsequent audit INSERT. On Postgres this app-layer enforcement is replaced by per-domain read-only
roles (P2).

**⑤ Output filtering.** [`filter_rows`](../backend/app/analytics/output_filter.py) caps at
`MAX_RESULT_ROWS = 200` and redacts every column in `DomainConfig.sensitive_columns` to `[redacted]`.
`RAW_PII_ROLES` is empty — analytics is aggregate-only for *every* role in the MVP. Declared sensitive sets:

| Domain | Redacted columns |
|---|---|
| hr | `full_name`, `personal_email`, `personal_phone`, `pan`, `aadhaar_last4`, `bank_account_last4`, `bank_ifsc`, `uan`, `esic_number`, `date_of_birth`, `net_pay`, `gross_pay` |
| patients | `full_name`, `date_of_birth`, `abha_id`, `blood_group`, address fields, `emergency_contact`, `user_id`, `ai_summary` |
| billing | `policy_no`, `member_id`, `account_number`, `invoice_number`, `claim_number`, `patient_id` |
| doctors | `registration_number`, `user_id` (names are public directory data and are permitted) |
| operations, inventory | none — aggregate, non-PII by construction |

This is defence-in-depth for the ad-hoc path: certified metrics are already aggregate, but a free-form
query that surfaced a name or salary column has those values masked *before* they reach the model or the user.

**Plus the residency guard (§3.1)** and the append-only audit trail, which together make the platform's
DPDP posture demonstrable rather than asserted.

**Compliance fit.** The analytics layer is strictly read-only, so root `CLAUDE.md` rule #2 (no auto-saved
AI output / mandatory HITL gate) is satisfied trivially — there is no mutation to gate. `analytics_audit`
is deliberately distinct from `audit_logs`, which only covers `/api/patients/*` HTTP mutations and captures
neither queries nor results.

---

## 6. Data model

### `analytics_audit` — [`models/analytics_audit.py`](../backend/app/models/analytics_audit.py)

Append-only by convention (no UPDATE/DELETE anywhere in app code). Portable column types only
(`sa.Uuid`, `sa.JSON`, `sa.String`, `sa.Text`, `sa.Integer`, `sa.Boolean`) per root rule #5, so the same
model runs on SQLite and Postgres.

| Group | Columns |
|---|---|
| identity | `id` (uuid pk), `timestamp` (server default `now()`, indexed) |
| actor | `user_id` (indexed), `role`, `language` |
| request | `question` (text), `intent`, `route`, `decision`, `blocked_reason` |
| evidence | `domains` (JSON), `generated_sql` (JSON map), `tables_touched` (JSON), `row_count`, `result_hash` (sha256), `metrics_used` (JSON), `certified` |
| model provenance | `provider`, `model`, `latency_ms` |
| correlation | `request_id` |

Migrations: [`0061_analytics_audit.py`](../backend/alembic/versions/0061_analytics_audit.py) creates the
table plus indexes on `user_id` and `timestamp`;
[`0062_analytics_audit_metrics.py`](../backend/alembic/versions/0062_analytics_audit_metrics.py) adds the
`metrics_used` / `certified` provenance columns via `batch_alter_table` (SQLite-safe).

### Read-side tables

The platform owns no analytical tables of its own — it reads the operational schema directly through the
per-domain allow-lists (`operations_metrics`, `department_loads`, `ai_alerts`, `hospitals`, `invoices`,
`insurance_claims`, `employees`, `departments`, `patients`, `appointments`, `doctors`, `specialties`,
`inventory_items`, `inventory_supply_batches`, `inventory_stores`, …). See
[`database_schema.md`](./database_schema.md).

### Demo data

[`backend/scripts/seed_analytics_demo.py`](../backend/scripts/seed_analytics_demo.py) is idempotent and
seeds three branches (Kanpur / Lucknow / Gorakhpur), operations metrics + department loads, invoices,
departments + employees, specialties, synthetic patients, inventory items/stores/batches (including
deliberate low-stock and near-expiry cases), and the `leadership@saralhealth.co.in` login. Doctor rows
are never created here — the doctors domain reuses the genuine panel from the main seed.
All of it is synthetic; no real PHI.

---

## 7. API contract

All routes require `leadership_analytics` or `admin`. Schemas:
[`schemas/analytics.py`](../backend/app/schemas/analytics.py).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/analytics/health` | Active provider/model, endpoint geography, region, `allowed_for_real_data`, `synthetic_database`, `inference_allowed`. The fastest way to prove, live, that OpenAI is bound to synthetic data only. No LLM call. |
| `GET` | `/api/analytics/metrics?domain=` | Certified metric definitions incl. canonical SQL, bilingual labels, grain, tables, owner/approver, version — the "how was this calculated?" surface. |
| `GET` | `/api/analytics/audit?limit=` | Recent audit rows, newest first (`limit` clamped to 1–200). |
| `POST` | `/api/analytics/ask` | Ask one question. |

**Request** — `AnalyticsAsk`: `question` (1–2000 chars, whitespace-stripped), `language` (`"en"` \| `"hi"`),
`history[]` (declared for multi-turn; not yet consumed by the graph).

**Response** — `AnalyticsAnswer`:

```jsonc
{
  "answer": "…grounded prose…",
  "decision": "answered",              // answered | blocked | no_data
  "route": "planner",                  // fast | planner | blocked
  "intent": "cross_domain",
  "blocked_reason": null,
  "plan": ["Query the Operations agent", "…"],
  "domains": ["operations", "hr"],
  "generated_sql": { "operations:bed_occupancy": "SELECT …" },
  "tables_touched": ["hospitals", "operations_metrics"],
  "row_count": 3,
  "metrics_used": ["bed_occupancy"],
  "certified": true,
  "results": [ /* AnalyticsResultSet[] — see below */ ],
  "suggestions": []                    // populated only on no_data
}
```

`AnalyticsResultSet` — `{domain, label_en, label_hi, metric_key, metric_label_en, metric_label_hi, unit,
columns[], rows[]}`. Rows are already output-filtered (redacted + capped at 200) and further truncated to
**50 rows per set** in the service before serialisation, so the payload can never carry columns the
caller's role may not see.

---

## 8. Frontend

**Entry** — [`frontend/app/(admin)/analytics/page.tsx`](../frontend/app/(admin)/analytics/page.tsx), wrapped
in `<AdminGuard allow={["leadership_analytics","admin"]} portal="analytics">`. Four tabs; *Ask AI* renders
`<AskAiPanel />`.

**Chat panel** — [`components/analytics/AskAiPanel.tsx`](../frontend/components/analytics/AskAiPanel.tsx):

- **State** — local `ChatMessage[]` (`{role, content, meta?: AnalyticsAnswer}`). Asking is a TanStack Query
  `useMutation`; the user bubble is appended optimistically in `onMutate`. Two `useQuery` reads back the
  side rail: `["analytics","metrics"]` (certified metric list) and `["analytics","audit"]` (last 10 rows),
  the latter invalidated after every successful ask so the audit trail visibly updates live.
- **Connected-sources strip** — all six domains with their brand colour, icon, and a NEW badge on
  patients / doctors / inventory.
- **Empty state** — eight categorised starter prompts, one per domain plus a cross-domain opener; clicking
  one submits it directly.
- **Voice** — [`useSpeech`](../frontend/lib/hooks/useSpeech.ts) wraps the browser Web Speech API:
  one-shot `SpeechRecognition` (`hi-IN` / `en-IN` from the active app language) feeds the transcript
  straight into the pipeline; `speechSynthesis` reads answers aloud when the toggle is on. Browser-native
  rather than a server pipeline — zero dependencies, no audio round-trip. Both controls hide themselves
  when unsupported (`sttSupported` / `ttsSupported`).
- **Provenance disclosure** — every assistant bubble shows a certified ✓ / uncertified badge, a
  fast-vs-planner route badge, coloured domain pills, and a collapsible panel with metrics used, the plan
  todos, the generated SQL per domain in a `<pre>`, tables touched, and row count.
- **No-data affordance** — `suggestions[]` render as one-tap chips that re-ask a certified capability.

**Visualisation** — [`ResultChart.tsx`](../frontend/components/analytics/ResultChart.tsx) picks the form
from the shape of each result set (the data's job selects the mark):

| Shape | Rendered as |
|---|---|
| 1 row × 1 numeric column, no label column | stat tile — a headline number is not a chart |
| ≥ 1 row, ≥ 1 numeric + ≥ 1 label column | horizontal bar list (first 8 rows, `+N` overflow note) |
| anything else | compact table — the always-readable fallback |

Every chart is a single series, so bars use the one brand hue (`bg-primary`) with no legend; values and
labels always render in text tokens, never in the series colour; every row shows its exact value as text.
Numbers use `en-IN` grouping (1,65,000).

**API client** — `analyticsApi` in [`frontend/lib/api.ts`](../frontend/lib/api.ts) (`health`, `ask`,
`metrics`, `audit`).

**i18n** — every string ships in both `lib/i18n/en.ts` and `lib/i18n/hi.ts` under `t.analytics` /
`t.analytics.chat` (root rule #6). The backend independently detects Hindi from the question script, so a
Hindi question typed in the English UI still returns a Hindi answer with Hindi metric labels.

---

## 9. Configuration, testing, operations

### Settings — [`backend/app/config.py`](../backend/app/config.py)

| Setting | Default | Meaning |
|---|---|---|
| `ANALYTICS_LLM_PROVIDER` | `openai` | `openai` (dev) \| `bedrock` (prod) |
| `ANALYTICS_LLM_MODEL` | `""` | empty → falls back to `OPENAI_MODEL` |
| `ANALYTICS_REAL_DATA_PROVIDERS` | `bedrock` | comma list; membership is necessary but not sufficient for real data (geography must also be `in_region`) |
| `ANALYTICS_SYNTHETIC_DATA` | `false` | marks a seeded staging DB / CI as synthetic |
| `ANALYTICS_BEDROCK_REGION` | `ap-south-1` | region for the in-region path |
| `OPENAI_API_KEY` | — | absent ⇒ certified + offline-synthesis path only; the platform still works |

### Tunable limits (in code, one place each)

| Constant | Value | Where |
|---|---|---|
| `DEFAULT_MAX_ROWS` | 1000 | `validator.py` — injected SQL LIMIT |
| `MAX_RESULT_ROWS` | 200 | `output_filter.py` — rows crossing into the answer layer |
| rows per result set in the API payload | 50 | `analytics_service.ask` |
| `_MAX_METRICS` | 3 | `planner.py` — certified metrics per question |
| `_CAPACITY_THRESHOLD` | 85 | `synth.py` — utilisation ⚠ flag |
| `MAX_BAR_ROWS` | 8 | `ResultChart.tsx` |

### Test suite — 14 files, ~1,035 lines, `backend/tests/test_analytics_*.py`

| File | Covers |
|---|---|
| `test_analytics_validator.py` | LIMIT injection, in-scope joins, out-of-allow-list rejection, cross-domain join, DELETE/INSERT, stacked statements |
| `test_analytics_isolation.py` | per-domain allow-list blocks, **compromised-planner exfiltration attempt**, classifier routing |
| `test_analytics_guards.py` | synthetic vs. real classification, OpenAI blocked in production, Bedrock allowed |
| `test_analytics_model_config.py` | geography derivation, real-data safety, Bedrock `NotImplementedError` until P1 |
| `test_analytics_semantic.py` | metric loading, in-scope validation, bilingual labels, alias specificity, caching |
| `test_analytics_planner.py` / `_planner_path.py` | certified-first planning, specific-alias precedence, fast vs. planner routing |
| `test_analytics_multitable.py` | multi-metric planning, shadow filter, 3-table joins, no-data capability listing, offline insights |
| `test_analytics_operations.py` / `_hr.py` / `_new_domains.py` | grounded rows per domain, dialect portability, patients PII redaction, doctors/inventory isolation |
| `test_analytics_output_filter.py` | HR + billing redaction, row cap |
| `test_analytics_bilingual.py` | Devanagari detection, bilingual refusal, Hindi labels, Hindi no-data |
| `test_analytics_audit.py` | audit row written and readable |

### Operating notes

- Metric YAML is `lru_cache`d at process level — **restart the backend after editing `backend/semantic/*.yml`**.
- The compiled graph is likewise cached (`build_analytics_graph`, `lru_cache(maxsize=1)`); node code changes
  need a restart unless the dev server reloads.
- `GET /api/analytics/health` is the single check for "which model, which geography, is inference permitted".
- Setup / seed / demo script: [`runbooks/ai-analytics-platform-mvp-demo-runbook.md`](./runbooks/ai-analytics-platform-mvp-demo-runbook.md).

---

## 10. Known limits and the production bridge

The design is deliberately **one architecture, two substrates**: the same graph, nodes, validator, semantic
layer, and audit run in production by changing two thin seams — `model_config.py` (provider) and `guards.py`
(residency). Everything else is substrate-agnostic today.

**Current limits (accurate as of this document):**

| Limit | Detail |
|---|---|
| No multi-turn memory | `AnalyticsAsk.history` is accepted but the graph does not consume it; each question is independent. |
| Keyword classification | Routing is keyword-scored, not model-classified. A question using none of the registered keywords falls to `operations` by insertion order. |
| Bedrock not wired | `build_chat_model` raises `NotImplementedError` for `bedrock` — the seam is explicit rather than silently missing. |
| Audit is best-effort | A failed audit write logs and continues; it does not block the answer. |
| SQLite read-only is app-layer | `PRAGMA query_only` rather than a real per-domain database role. |
| Single repair attempt | One retry for ad-hoc SQL; certified metrics are never repaired. |
| Ask-AI only | The Overview / Patients / Staffing tabs run on client-side synthetic data, not this pipeline. |

**Production phases** (per the build plan):

- **P1** — wire Bedrock `ap-south-1` regional endpoints in `model_config.build_chat_model`; the guard
  already permits it and rejects cross-region/global endpoints by geography.
- **P2** — replace app-layer read-only enforcement with genuine per-domain read-only Postgres roles + RLS,
  keeping the validator as redundancy (defence in depth, not replacement).
- **P3** — harden `analytics_audit` into a fail-closed, hash-chained / WORM store: no answer returns
  without a durable audit record.

**Extension recipe — adding a domain** (all six existing domains were added this way):

1. Add a `DomainConfig` to `domains.py`: `tables` allow-list, hand-curated `schema_context` with documented
   join keys, routing `keywords`, `sensitive_columns`.
2. Register it in `REGISTRY` (insertion order is the classification tie-break).
3. Write `backend/semantic/<domain>.yml` with certified metrics — bilingual labels, aliases, `grain`,
   `tables`, owner/approver, and a portable `sql` (plus `sql_postgres` if the metric needs dialect-specific
   date/age functions).
4. Add tests: metrics load in-scope, classifier routes to it, allow-list blocks a foreign table, PII
   redaction if the domain carries any.
5. Add the domain's colour/icon/label to `DOMAIN_META` + `DOMAIN_ORDER` in `AskAiPanel.tsx` and the
   `t.analytics.chat.domains` keys in **both** `en.ts` and `hi.ts`.
