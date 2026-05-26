# Backend Architecture

Deep reference for the FastAPI service. Read on demand. For the
auto-loaded rules see [`backend/CLAUDE.md`](./CLAUDE.md). For the
delivery state + full API tables see
[`../CODE_DOCUMENTATION_REPORT.md`](../CODE_DOCUMENTATION_REPORT.md).

---

## 1. Lifespan & startup contract

`main.py` runs this sequence inside the FastAPI `lifespan` context:

1. Configure `structlog` — pretty console in dev, JSON elsewhere.
2. `SELECT 1` against the DB — **fatal if it fails**.
3. Ping Redis — non-fatal; degrade to `_MemoryRedis`.
4. Start APScheduler (`AsyncIOScheduler`).
5. Yield → app accepts traffic.
6. Shutdown: stop scheduler, dispose engine, log clean exit.

Why this order: the DB is a hard dependency, Redis isn't. The scheduler
must start after the DB ping because the only job today (metrics jitter)
queries `operations_metric`.

---

## 2. Middleware stack

Order matters because they share a `request_id` for log↔audit correlation.
Wired in `main.py`:

```python
app.add_middleware(ConsentMiddleware)     # outermost — blocks unauth'd PHI access
app.add_middleware(AuditMiddleware)       # writes audit row for /api/patients/*
app.add_middleware(RequestIDMiddleware)   # innermost — stamps every request
app.add_middleware(CORSMiddleware, ...)
```

| Middleware | Activates for | Behaviour |
|---|---|---|
| `RequestIDMiddleware` | Every request | Stamps UUID, exposes as `X-Request-ID`, attaches via `structlog.contextvars` |
| `AuditMiddleware`     | `/api/patients/*` only | Writes append-only `audit_logs` row. Best-effort — failure logs warning, never blocks |
| `ConsentMiddleware`   | `/api/patients/{id}/...` only | Checks active `medical_care` consent. **Fail-open** on lookup errors |

The caregiver subsystem has its own audit table (`caregiver_audit_log`)
written via `caregiver_service.write_audit()` — intentionally separate
because the rows carry DPDP-§8(6)-specific fields.

---

## 3. Authentication

Two distinct sign-in flows produce the same JWT shape:

| Flow | Route | Payload |
|---|---|---|
| Patient (mobile + password → OTP) | `POST /api/auth/patient/login` → `/otp/verify` | `{sub, role: "patient", patient_id}` |
| Staff (username + password) | `POST /api/auth/staff/login` | `{sub, role: "doctor"\|"admin"\|"pharmacist"\|"nurse", doctor_id?}` |

JWT carries access (24h) + refresh (30d). Refresh tokens are allow-listed
in Redis; logout blacklists them.

### Dependency hierarchy

```
get_current_user        ← any signed-in user
└── get_current_patient ← must be patient role + have patient_id claim
    └── get_active_patient_id ← resolves X-Acting-For for caregiver context
get_current_doctor      ← must be doctor role + have doctor_id claim
get_current_admin       ← must be admin OR doctor role
```

`get_active_patient_id` is **the key dependency** for the caregiver
subsystem. Header missing → returns `user.patient_id` from JWT. Header
present → validates active caregiver relationship → returns dependent's
UUID. Tampered header → 403.

### "Oldest Patient wins" pattern (post-0010 hotfix)

`auth_service` resolves a User's self-Patient row with:

```python
patient = (
    await db.execute(
        select(Patient)
        .where(Patient.user_id == user.id)
        .order_by(Patient.created_at.asc())
        .limit(1)
    )
).scalars().first()
```

Necessary because a caregiver's `User` can legitimately have multiple
`Patient` rows (self + dependents that share their phone). The oldest
is always the self-Patient because dependents are created later. See
the §19.2 narrative in the root index for full root-cause.

---

## 4. Routers (18 total, mounted in `main.py`)

| File | Prefix | Purpose |
|---|---|---|
| `health.py`          | `/api` | Health / live / ready probes |
| `auth.py`            | `/api/auth` | Patient + staff sign-in, OTP, refresh, logout |
| `patients.py`        | `/api/patients` | `/me/*` + legacy `/{patient_id}/*` |
| `doctors.py`         | `/api/doctors` | Public directory + search + per-doctor queue |
| `doctor_portal.py`   | `/api/doctor` | 60+ endpoints — queue, canvas, notes, prescriptions, IPD, schedule, AI, templates |
| `specialties.py`     | `/api/specialties` | Public list + detail |
| `hospitals.py`       | `/api/hospitals` | Public list + detail |
| `appointments.py`    | `/api/appointments` | Slots, booking, cancel, SOAP fetch |
| `records.py`         | `/api/records` | Generic health record + report fetch |
| `aria.py`            | `/api/aria` | Chat, STT, TTS, booking flow |
| `operations.py`      | `/api/operations` | Dashboard metrics + alerts + facilities |
| `copilot.py`         | `/api/copilot` | SSE brief / SOAP + HITL accept/reject |
| `grievance.py`       | `/api/grievance` | Public submit + admin queue |
| `lab_reports.py`     | `/api/lab-reports` | Patient list / detail / trending / mark-viewed |
| `prescriptions.py`   | `/api/prescriptions` | Patient list / detail / refill request |
| `billing.py`         | `/api/billing` | Invoice list / detail / summary |
| `notifications.py`   | `/api/notifications` | List / unread-count / mark read |
| `pharmacy.py`        | `/api/pharmacy` | Fulfilment queue + status transitions |
| `caregivers.py`      | `/api/caregiver` | Profile + dependents + relationships + consent OTP |

Full endpoint tables: [`CODE_DOCUMENTATION_REPORT.md §2`](../CODE_DOCUMENTATION_REPORT.md#2-api-reference).
Router-writing conventions: [`backend/app/routers/CLAUDE.md`](./app/routers/CLAUDE.md).

---

## 5. Services (16 total)

| File | Owns |
|---|---|
| `auth_service.py`           | Patient + staff sign-in, JWT issue, OTP cache, password rotation |
| `patient_service.py`        | Dashboard composition, vitals/meds/appointments queries, profile update with consent stamping |
| `appointment_service.py`    | Slot availability, double-booking prevention, status machine |
| `doctor_service.py`         | Public doctor list/search, doctor profile assembly |
| `caregiver_service.py`      | Relationship CRUD, OTP cache (in-process + asyncio lock), audit write, permission helper |
| `aria_service.py`           | LangGraph orchestrator entry point, session management, voice pipeline |
| `health_insights_service.py`| LangGraph `gather → score → summarise` pipeline runner |
| `lab_report_service.py`     | List/detail/trending/AI summary |
| `prescription_service.py`   | List/detail/refill, fulfilment state machine on pharmacy side |
| `billing_service.py`        | Invoice list/detail, summary aggregation, payment recording |
| `notification_service.py`   | Multi-channel notification creation + read tracking |
| `operations_service.py`     | Metrics card assembly, alert prioritisation, facility metadata |
| `copilot_service.py`        | SSE stream orchestrator for doctor-portal AI flows |
| `record_service.py`         | Generic health record + report fetch |
| `search_service.py`         | Meilisearch indexing + querying |

Service-writing conventions: [`backend/app/services/CLAUDE.md`](./app/services/CLAUDE.md).

---

## 6. Models & migrations

21 SQLAlchemy models in `app/models/`. Migration head: **0010**.

Full field-by-field catalogue: [`CODE_DOCUMENTATION_REPORT.md §3`](../CODE_DOCUMENTATION_REPORT.md#3-data-models--database-schema).
Model-writing conventions: [`backend/app/models/CLAUDE.md`](./app/models/CLAUDE.md).

### Migration discipline

- One migration per feature/fix. Sequential 4-digit prefixes.
- Always use `render_as_batch=True` (set in `alembic/env.py`) — required for `ALTER TABLE` on SQLite.
- Hand-edit autogenerate output to remove noise (whitespace-only column changes, etc.).
- Backfills go in the same migration file's `upgrade()` as raw SQL.

---

## 7. AI subsystems

### 7.1 Doctor-portal AI (`app/ai/`)

```
app/ai/
├── client.py           AnthropicClient + DemoClient factory
├── anthropic_client.py Anthropic SDK wrapper with DemoClient fallback on APIError
├── demo_client.py      Deterministic canned SSE responses
├── prompts.py          System prompts for SOAP / brief / drug-interaction / discharge
├── symptom_router.py   Rule-based triage (specialty routing)
└── health_insights/    LangGraph pipeline (see 7.3)
```

Used by: `copilot_service`, `services/aria_service` (legacy fallback path),
`services/health_insights_service`.

Streaming protocol: Server-Sent Events over POST. Event types:
`token`, `soap`, `discharge`, `interaction`, `done`, `error`.

### 7.2 Aria chatbot (`app/aria/`)

```
app/aria/
├── state.py        AriaState TypedDict — graph node payload
├── graph.py        build_aria_graph() — module-level cache
├── nodes.py        detect_language → classify_intent → (emergency | scope_guard | consent → retrieve → generate)
├── retriever.py    4-tier BM25 waterfall over knowledge_base/regency_knowledge.md
├── prompts.py      CONSENT_TEMPLATES, SCOPE_GUARD, EMERGENCY_RESPONSE, GREETINGS
├── tts.py          OpenAI TTS-1 nova mp3 (base64)
└── doctor_lookup.py Booking-flow doctor search
```

Knowledge source: `backend/knowledge_base/regency_knowledge.md` —
chunks delimited by `---` with `CHUNK_ID`, `INTENT`, `KEYWORDS`,
`TRIGGERS`, `LANG_ALIASES` frontmatter.

### 7.3 Patient health-insights pipeline (`app/ai/health_insights/`)

```
gather_patient_snapshot → score_node → summarise_node
```

- `data_gather.py` — pulls vitals + active meds + 90d labs + diagnoses
- `nodes.py` — `score_node` (deterministic), `summarise_node` (OpenAI)
- `state.py` — `HealthInsightsState` TypedDict
- `graph.py` — `build_insights_graph()` module-level cache

Endpoint: `POST /api/patients/me/ai-insights/regenerate`. Caregiver-aware via `get_active_patient_id`.

---

## 8. Background jobs (`app/tasks/`)

| Job | Cadence | What |
|---|---|---|
| `metrics_jitter` | every 30 s | `OperationsMetric.value_current` ± 5 %, `DepartmentLoad.load_percent` ± 10 % |

Adding a job: drop a module in `app/tasks/` exposing `start(scheduler)`
and `stop(scheduler)`, register both calls inside the `lifespan`
context manager in `main.py`.

Pending jobs documented in `CODE_DOCUMENTATION_REPORT.md §7.2`:
- `minor_turns_18` (caregiver — flip `parent_of_minor` relationships on the 18th birthday)
- `annual_reconsent` (caregiver — annual re-consent ping for `adult_child_of_elder`)

---

## 9. Search backend (Meilisearch)

- Service: `app/services/search_service.py` (SDK: `meilisearch-python-sdk`).
- Indexes: `doctors`, `patients` — typo-tolerant via defaults.
- Indexing happens on `seed.py` run + on `scripts/import_doctors_csv.py`.
- No streaming sync — re-run seed after bulk inserts.

---

## 10. Testing

9 pytest modules in `backend/tests/`. Coverage gate: `fail_under = 70`.

| Module | Covers |
|---|---|
| `test_auth.py`         | OTP, refresh, logout, JWT 401 gate |
| `test_patients.py`     | `/me/*` shape, dashboard composition |
| `test_appointments.py` | Slots, booking, conflict 409, cancel |
| `test_doctors.py`      | List, filter, 404 |
| `test_aria.py`         | Chat streaming, emergency hard-route, Hindi parity, triage |
| `test_copilot.py`      | Brief / SOAP SSE, HITL accept/reject, grievance |
| `test_operations.py`   | Metrics / alerts / facilities shape |
| `test_health.py`       | `/api/health`, `/live`, `/ready` |
| `conftest.py`          | Async client fixture, `FakeRedis`, isolated DB per test |

Coverage gaps: caregiver, health-insights, notifications, billing — `CODE_DOCUMENTATION_REPORT.md §6.3`.

---

## 11. Cross-cutting concerns

### Caregiver "acting-for" context

The `X-Acting-For: <patient_uuid>` header is the contract that lets a
caregiver act as their dependent across every `/me/*` endpoint without
changing URL shapes. See `Architecture.md §19.11` (root index).

### Audit + consent

Every patient-data mutation goes through `AuditMiddleware`. Every
patient-data read goes through `ConsentMiddleware`. Caregiver
mutations write a separate audit row via `caregiver_service.write_audit()`.

### DPDP policy versioning

Every consent capture pins `consent_policy_version` (currently
`"2026-05-v1"` from `app/schemas/patient.py:DPDP_POLICY_VERSION`).
Bumping the version requires shipping the new copy + retaining the old
for "what did I agree to" requests.
