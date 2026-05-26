# Regency Healthcare — Architecture Guide

This document is the single read for a new full-stack developer joining the
project. It explains *how* the system is put together, where to look when
debugging, and which conventions must hold for new code.

For a quick-start (`make dev`, demo creds), see [`README.md`](./README.md).
For the original product spec, see the PRD that created the doctor portal in
the project memory.

---

## 1. Repository layout

```
regency_healthcare/
├── backend/                         FastAPI + SQLAlchemy 2.0 (async) + Alembic
│   ├── app/
│   │   ├── main.py                  App factory + middleware + router mounts
│   │   ├── config.py                Pydantic settings — single source of env truth
│   │   ├── database.py              Async engine, Base, TimestampMixin, get_db()
│   │   ├── dependencies.py          FastAPI DI — CurrentUser, role gates,
│   │   │                              get_active_patient_id (X-Acting-For)
│   │   ├── redis_client.py          Real Redis or in-memory fallback
│   │   ├── ai/                      LLM client factory (Anthropic + Demo) +
│   │   │                              prompts + symptom_router +
│   │   │                              health_insights/ LangGraph pipeline
│   │   ├── aria/                    Aria chatbot — LangGraph nodes, BM25
│   │   │                              retriever, prompts, TTS, doctor lookup
│   │   ├── middleware/              request-id, audit log, consent enforcement
│   │   ├── models/                  ORM tables (User, Patient, Doctor,
│   │   │                              Caregiver*, Encounter, LabReport,
│   │   │                              Prescription*, Invoice*, Notification, …)
│   │   ├── schemas/                 Pydantic request / response models
│   │   ├── services/                Business logic — routers stay thin
│   │   ├── routers/                 HTTP routes per domain (incl. caregivers,
│   │   │                              aria, lab_reports, prescriptions,
│   │   │                              billing, notifications, pharmacy)
│   │   └── tasks/                   APScheduler background jobs (metric jitter)
│   ├── alembic/versions/            0001 → 0010 — one per feature/fix
│   ├── knowledge_base/              Aria RAG source (regency_knowledge.md)
│   ├── scripts/                     One-shot tools (CSV doctor import, etc.)
│   ├── seed.py                      Demo data loader — `make seed` runs this
│   └── tests/
│
├── frontend/                        Next.js 14 (App Router) + TS + Tailwind
│   ├── app/                         Route groups by audience
│   │   ├── (public)/                Marketing + appointments + staff-login
│   │   ├── (portal)/                Patient portal — needs patient JWT.
│   │   │                              Includes /portal/caregiver/dependents/*
│   │   ├── (admin)/                 Operations / Co-Pilot / Pharmacy /
│   │   │                              Nurse / Grievance / Staff hub
│   │   └── (doctor)/                Doctor's portal — queue, canvas, IPD, schedule
│   ├── components/
│   │   ├── layout/                  Navbar, Footer, AdminGuard, PortalHeader
│   │   ├── doctor/                  All doctor-portal feature components
│   │   │   ├── shell/               DoctorShell, DoctorSidebar, DoctorHeader, NotificationBell
│   │   │   ├── queue/               QueueBoard, QueuePatientCard, StatusDropdown, EmergencyInsertModal
│   │   │   ├── canvas/              ClinicalCanvas, PatientBanner, CanvasTabs, VitalsTable, MedicationsList, VisitHistory
│   │   │   ├── notes/               SOAPEditor, NoteCard, NoteAmendModal, VoiceDictation, TemplateSelector, AISOAPStream, AIOutputReview
│   │   │   ├── prescription/        PrescriptionBuilder, DrugSearchInput, DrugRow, InteractionResultCard, PrescriptionPDFButton
│   │   │   ├── ai/                  AICopilotSidebar, PatientBriefStream, DrugInteractionPanel, AIStatusBadge
│   │   │   ├── ipd/                 IPDPatientList, IPDPatientCard, IPDCanvas, DischargePanel
│   │   │   └── schedule/            SlotGrid, WeekStrip, ScheduleStats, BlockTimeModal, BookedListPanel
│   │   ├── patient/                 Patient-portal chrome
│   │   │   └── shell/               PatientShell, PatientSidebar, PatientHeader,
│   │   │                              PatientMobileNav, ManagingBanner
│   │   ├── caregiver/               ProfileSwitcher dropdown
│   │   ├── aria/                    Patient-facing AI chatbot
│   │   ├── doctors/                 Public doctor cards
│   │   └── ui/                      Headless primitives (button, card, dialog…)
│   ├── lib/
│   │   ├── api.ts                   Typed API client + every domain type.
│   │   │                              Auto-attaches Authorization + X-Acting-For.
│   │   ├── store.ts                 Zustand store (auth + locale + UI flags +
│   │   │                              activeDependentId/Name for caregivers)
│   │   ├── utils/sse.ts             POST-based SSE consumer for streaming AI
│   │   ├── i18n/                    EN + HI dictionaries; useI18n() hook
│   │   └── hooks/                   useToast, useRequireAuth, useI18n
│   └── mocks/                       MSW handlers — frontend works without backend
│
├── docker-compose.yml               Postgres, Redis, Meilisearch, backend, frontend
├── Makefile                         dev / seed / migrate / test / lint / logs
├── Architecture.md                  This file — single source of architectural truth
├── CODE_DOCUMENTATION_REPORT.md     Latest documentation-pass log
└── README.md
```

---

## 2. Top-level architecture

```
                       ┌────────────────────────┐
                       │      Browser           │
                       │  (Next.js 14 SSR/CSR)  │
                       └───────────┬────────────┘
                                   │  fetch (JSON or SSE)
                                   ▼
                       ┌────────────────────────┐
                       │   Next.js rewrites     │  /api/* → http://backend:8000
                       └───────────┬────────────┘
                                   │
                  ┌────────────────┼─────────────────┐
                  ▼                ▼                 ▼
       ┌──────────────────┐ ┌──────────┐ ┌─────────────────┐
       │  FastAPI app     │ │  Redis   │ │   Meilisearch   │
       │  (uvicorn)       │ │ (cache,  │ │ (doctor/patient │
       │   Routers        │ │  OTP)    │ │     search)     │
       │   + Services     │ └──────────┘ └─────────────────┘
       │   + ORM (async)  │
       └────────┬─────────┘
                │
                ▼
       ┌────────────────┐         ┌──────────────────────┐
       │  PostgreSQL    │         │  Anthropic API       │
       │  (or SQLite    │         │  (Claude)            │
       │   in dev)      │         │  ↳ DemoClient when   │
       └────────────────┘         │     no API key set   │
                                  └──────────────────────┘
```

Key invariants:

1. **MSW first** in development — the frontend can run with the backend
   stopped. Every new endpoint must have a matching handler in
   `frontend/mocks/handlers/*.ts`.
2. **AI is optional** — `ANTHROPIC_API_KEY` empty → `app.ai.demo_client.DemoClient`
   serves canned responses so demos never hit a paid endpoint.
3. **Redis is optional** — empty `REDIS_URL` → in-process `_MemoryRedis`.
   Single-worker dev only; production must point at real Redis.
4. **Portable ORM types** — `sa.Uuid`, `sa.JSON`, `sa.String`. No
   `sqlalchemy.dialects.postgresql.*` imports — they break SQLite tests.

---

## 3. Authentication & authorization

There are **two distinct sign-in flows**:

| Flow                              | Route prefix             | Token issuer                    |
|-----------------------------------|--------------------------|---------------------------------|
| Patient OTP login                 | `POST /api/auth/otp/*`   | `app.services.auth_service`     |
| Staff username/password (demo)    | `POST /api/auth/staff/login` | MSW handler (replace in prod)   |

Both produce an HS256 JWT containing `{ sub, role, patient_id? }`. Browser
code stores it in `useAppStore` (Zustand + `persist`); every authenticated
request adds `Authorization: Bearer <jwt>`.

### Server-side role gates (FastAPI DI)

```python
from app.dependencies import (
    get_current_user, get_current_patient, get_current_doctor,
    get_current_admin, get_active_patient_id,
)

@router.get("/me")
async def me(user: CurrentUser = Depends(get_current_user)): ...

@router.get("/queue")
async def queue(user: CurrentUser = Depends(get_current_doctor)): ...

# Caregiver-aware patient endpoint — resolves the dependent the caller is
# "acting for" via the X-Acting-For header, falling back to the JWT's own
# patient_id when the header is absent. See §19.11.
@router.get("/me/vitals")
async def my_vitals(patient_id: UUID = Depends(get_active_patient_id)): ...
```

`get_active_patient_id` validates that the caller has an `active`
relationship with the requested `dependent_patient_id` before returning
it. A tampered header from caregiver A pointing at caregiver B's
dependent yields HTTP 403.

### Client-side route guards (React)

| Guard                  | Allowed roles               | Redirects to               |
|------------------------|-----------------------------|----------------------------|
| `<AdminGuard>`         | `admin` (override per page) | `/staff-login?portal=…`    |
| `<DoctorGuard>`        | `doctor`                    | `/staff-login?portal=doctor` |
| `useRequireAuth()`     | any signed-in user          | `/portal/login`            |

The guards are *UX-level* — the real authorization is the server-side
dependency. Never rely on client gates for security decisions.

---

## 4. Backend conventions

### Routers stay thin

A router function does three things: validate the request body via a
Pydantic schema, call a service function, map domain errors to HTTP
status codes. **Business logic lives in `app/services/`**, not in routers.

### Services are vendor-agnostic

A service module never imports an HTTP framework, an SDK, or middleware. It
takes typed inputs (DTOs / Pydantic models / IDs) and returns typed outputs.
This keeps services unit-testable without spinning up a TestClient.

### AI client is pluggable

```python
from app.ai import get_llm_client

client = get_llm_client()             # AnthropicClient or DemoClient
async for chunk in client.stream(
    system=DOCTOR_SOAP_GENERATE_SYSTEM,
    messages=[{"role": "user", "content": prompt}],
    max_tokens=1500,
): ...
```

`AnthropicClient` automatically falls back to `DemoClient` on `APIError`
inside the same call, so a transient outage doesn't break the UI.

### Migrations

- `alembic revision --autogenerate -m "add foo"` from `backend/`.
- Always commit both the migration file and any model edits in the same
  PR.
- `render_as_batch=True` is set in `alembic/env.py` so `ALTER TABLE` works
  on SQLite during local testing.

---

## 5. Frontend conventions

### Route groups

| Group       | URL pattern              | Layout chrome                          |
|-------------|--------------------------|----------------------------------------|
| `(public)`  | `/home`, `/doctors`, …   | Navbar + Footer + Aria chatbot         |
| `(portal)`  | `/portal/*`              | Navbar + PortalSidebar                 |
| `(admin)`   | `/operations`, `/copilot`, `/admin/grievances`, `/pharmacy`, `/staff-portal` | Navbar; each page has `<AdminGuard>` |
| `(doctor)`  | `/doctor/*`              | Self-contained: DoctorSidebar + DoctorHeader (no public Navbar) |

Route groups are **layout boundaries**, not URL segments — `(doctor)` adds
nothing to the URL. To get `/doctor/dashboard` you place files at
`app/(doctor)/doctor/dashboard/page.tsx`.

### State management

- **Server state** (anything that came from `/api/*`) → React Query.
  Keys are `["doctor", "queue"]`, `["doctor", "patient", id]`, etc.
- **Client state that survives reload** (auth, language) → Zustand store
  (`lib/store.ts`) with `persist` middleware.
- **Pure UI state** (modal open, hover) → `useState` in the component.

#### Caregiver-context scoping (May 2026)

Every patient-portal query must include the active caregiver context in
its React Query cache key so context switching never replays the
previous profile's data. Pattern:

```tsx
const acting = useAppStore((s) => s.activeDependentId);
const { data } = useQuery({
  queryKey: ["portal", "vitals", acting ?? "self"],
  queryFn: portalApi.vitals,
});
```

Why the suffix matters: invalidation alone (`qc.invalidateQueries({
queryKey: ["portal"] })`) only marks the cache stale — until the new
fetch lands React Query renders the previous slot. Adding the context
id makes the slot itself unique per profile, so switching from self →
dependent → self never leaks. See §19.11.

### API contract

Every request shape and every response shape lives in `lib/api.ts` as a
named TypeScript interface. The same interfaces are imported by MSW
handlers and by component code, so a contract drift causes a TS error
immediately.

### Streaming AI

Use `streamSSE<T>(url, body, onEvent, signal)` from `lib/utils/sse.ts`.
Wrap the streamed output in `<AIOutputReview>` or another HITL gate —
**no AI output is ever auto-saved**.

### i18n

Use the `useI18n()` hook to access the dictionary. Every user-facing
string must exist in both `lib/i18n/en.ts` and `lib/i18n/hi.ts`. A
missing key surfaces as `undefined` in the UI — easy to spot in QA.

---

## 6. Observability

- **Structured logs** — `structlog` in the backend, key=value in dev,
  JSON in prod. Always log via `log.info("event_name", key=value, …)` so
  log shippers can filter on the event name.
- **Request IDs** — `RequestIDMiddleware` stamps every request with a UUID
  and exposes it as `X-Request-ID` on the response. Pass that ID when
  reporting bugs.
- **Audit log** — `AuditMiddleware` writes a row to `audit_logs` for every
  mutating route. New mutating endpoints should land here automatically;
  if not, add a manual `audit_log()` call in the service.

---

## 7. Adding a feature — checklist

1. **Frontend types** — interfaces + `xxxApi` block in `lib/api.ts`.
2. **MSW handler** — return realistic mock data (`mocks/handlers/*.ts`).
3. **i18n keys** — English first, then Hindi parity.
4. **Components** — one file per concept under
   `components/{group}/{feature}/`. Use existing primitives (`Card`,
   `Button`, `Dialog`).
5. **Page** — add the route under the right group; wrap in the right guard.
6. **Backend Pydantic schemas** — request + response shapes.
7. **Backend service** — business logic, vendor-agnostic.
8. **Backend router** — thin wrapper that calls the service.
9. **Models + Alembic migration** — only when adding tables/columns.
10. **Tests** — service unit tests + an e2e test if the flow is critical.

---

## 8. Where to look first when debugging

| Symptom                              | Look at                                                      |
|--------------------------------------|--------------------------------------------------------------|
| Frontend build fails                 | `npx tsc --noEmit` in `frontend/`                            |
| Auth redirects in a loop             | `AdminGuard`, role on the JWT, `staff-login` portal mapping  |
| Streaming AI shows nothing           | DevTools → Network → `EventStream` tab — confirm `data:` lines |
| API returns 401                      | Token in `useAppStore`, expiry, JWT_SECRET parity            |
| MSW not intercepting                 | `public/mockServiceWorker.js` exists; `NEXT_PUBLIC_USE_MSW=true`; service worker registered in DevTools → Application |
| DB migration fails on SQLite         | Confirm models use portable types only (`sa.Uuid`, `sa.JSON`) |
| Background job not running           | `app/tasks/metrics_jitter.py` — APScheduler logs at startup  |
| Notification bell shows 0            | Check `["doctor", "notifications"]` query in React Query DevTools; verify MSW handler at `/api/doctor/notifications` |
| Templates panel is empty             | Check `["doctor", "templates"]` query; verify `GET /api/doctor/templates` MSW handler returns 29 items |
| Voice dictation button missing       | Browser doesn't support `webkitSpeechRecognition` — expected on Firefox; try Chrome/Edge |
| Patient canvas shows "Unknown Patient" | `patient_id` isn't in `_CANVAS`, `_QUEUE`, or `_IPD` — add seed data to `mocks/handlers/doctor.ts` |
| AI SOAP/discharge rejected by HITL   | Expected — doctor clicked Reject in `AIOutputReview`. No data was persisted. Re-generate. |
| Switching to dependent shows caregiver's data | Cache-key drift — confirm the page's `useQuery` key ends with `acting ?? "self"` (see §5 "Caregiver-context scoping" + §19.11) |
| Empty vitals/meds/appts on a known-good account | Two `Patient` rows shared one `user_id` (pre-0010 data). Run `alembic upgrade head` then confirm `select COUNT(*) from patients group by user_id having count>1` returns nothing. See §19.2 |
| Consent OTP "Dependent has no phone on file" | Dependent created post-0010 — phone lives in `Patient.emergency_contact["phone"]`. Fixed in `request_consent_otp`; verify the patient row has the field set. |

---

## 9. Documentation conventions

- **Python**: Google-style docstrings. Module-level docstring at the top
  of every module describes purpose + key conventions. Functions document
  Args/Returns/Raises only when non-obvious.
- **TypeScript**: TSDoc / JSDoc comments. Module-level block at the top
  of any file with non-trivial logic. Public exported symbols always
  have a comment.
- **Comments inline** are reserved for *why*, not *what*. The code says
  what; the comment says why this code instead of the alternative.

The documentation pass is rolling — see open commits tagged
`docs:` for the latest progress. New code should land already documented.

---

## 10. Doctor's Portal — feature architecture

The doctor portal is the largest feature set in the codebase. It occupies the
`(doctor)` route group and is entirely self-contained — no public Navbar or
Footer, just `DoctorSidebar` + `DoctorHeader`.

### 10.1 Shell (`components/doctor/shell/`)

| Component          | Purpose                                                     |
|--------------------|-------------------------------------------------------------|
| `DoctorShell`      | Root layout wrapper — sidebar + header + scrollable main    |
| `DoctorSidebar`    | Left-rail nav (Dashboard / Queue / Patients / Rx / IPD / Schedule) |
| `DoctorHeader`     | Sticky breadcrumb + NotificationBell + user chip + Sign Out |
| `NotificationBell` | Phase 5 — real-time unread count badge, popover dropdown with 10 most-recent notifications, mark-read actions. Polls via React Query `refetchInterval: 30_000` |

### 10.2 OPD Queue (`/doctor/queue`)

```
QueueBoard
├── StatusFilter chips
├── QueuePatientCard × n
│   └── StatusDropdown (WAITING → ARRIVED → IN_CONSULT → DONE / NO_SHOW)
└── EmergencyInsertModal (adds emergency patient at top of queue)
```

Queue data: `GET /api/doctor/queue` → `QueueAppointment[]`.
Status transitions: `PATCH /api/doctor/queue/{id}/status`.

### 10.3 Patient Canvas (`/doctor/patients/[id]`)

Two-column grid:

```
┌──────────────────────────────────────┬────────────────┐
│ PatientBanner (name, MRN, allergies) │                │
├──────────────────────────────────────┤ AICopilotSidebar│
│ CanvasTabs                           │  (sticky)      │
│   Summary / Notes / Prescriptions /  │  PatientBrief  │
│   Vitals / Medications / History     │  DrugInteract  │
└──────────────────────────────────────┴────────────────┘
```

The AI Co-Pilot sidebar is `position: sticky` on lg+ screens. The banner
scrolls naturally to avoid occluding the sticky sidebar.

### 10.4 Clinical Notes (`notes/`)

Three authoring modes inside `SOAPEditor`:

1. **Manual** — type directly into the four SOAP textareas (S/O/A/P).
2. **Voice** — `VoiceDictation` uses the Web Speech API to transcribe
   into the active section. Falls back gracefully when the browser
   doesn't support `webkitSpeechRecognition`.
3. **AI Generate** — `AISOAPStream` sends context to
   `POST /api/doctor/ai/soap-generate` (SSE), tokens stream into a live
   preview wrapped in `AIOutputReview`, doctor accepts or rejects.

**TemplateSelector** (Phase 5) — floating panel with 29 specialty templates.
Search + per-specialty filter chips. Selecting a template requires a
confirmation dialog before overwriting the draft.

Notes lifecycle: `DRAFT` → `SIGNED` (immutable). Amendments are separate
append-only records (`NoteAmendModal`).

### 10.5 Prescriptions (`prescription/`)

```
PrescriptionBuilder
├── DrugSearchInput (fuzzy search via MSW/backend)
├── DrugRow × n (dosage, frequency, duration, food instruction)
├── InteractionResultCard (AI-powered interaction checks)
└── PrescriptionPDFButton (client-side PDF generation)
```

Drug interaction checks: `POST /api/doctor/ai/drug-interactions` (SSE).
Results wrapped in `AIOutputReview` HITL gate.

### 10.6 IPD (`/doctor/ipd`)

```
IPDPatientList → IPDPatientCard × n → /doctor/ipd/[admissionId]
                                         └── IPDCanvas
                                               ├── Overview tab (vitals + meds)
                                               ├── Notes tab (reuses NoteCard)
                                               └── Discharge tab
                                                     └── DischargePanel
```

**Discharge workflow** (AI-assisted):
1. "Generate Discharge Summary" → SSE to `/api/doctor/ai/discharge-summary`.
2. Tokens stream into `AIOutputReview` HITL gate.
3. Accepted → editable form (5 sections).
4. "Sign & Discharge Patient" → `POST /api/doctor/ipd/{id}/discharge`.
5. Admission flips to `DISCHARGED`; immutable DISCHARGE note created.

### 10.7 Schedule (`/doctor/schedule`)

7-day calendar with:
- `ScheduleStats` — total / available / booked / blocked KPI cards.
- `WeekStrip` — day picker with per-day slot counts.
- `SlotGrid` — AVAILABLE (click → block), BOOKED (read-only, links to canvas),
  BLOCKED (click → free).
- `BlockTimeModal` — date + time range + reason form.
- `BookedListPanel` — right-rail booked slots with patient names.

Endpoints: `GET /api/doctor/schedule?week_of=`, `POST /api/doctor/schedule/block`,
`DELETE /api/doctor/schedule/block/{id}`.

---

## 11. AI features & streaming

All AI-generated content follows the **Human-in-the-Loop (HITL)** pattern:
stream → preview → accept/reject. Nothing is persisted until the doctor
explicitly accepts.

### Streaming protocol

The backend sends Server-Sent Events over a POST request. The frontend
consumes them via `streamSSE<T>(url, body, onEvent, signal)` in
`lib/utils/sse.ts`. Event shapes:

| Event type   | Payload                           | Used by                      |
|--------------|-----------------------------------|------------------------------|
| `token`      | `{ text: string }`                | All streaming features       |
| `soap`       | `{ subjective, objective, … }`    | AI SOAP generation           |
| `discharge`  | `{ admission_reason, … }`        | AI discharge summary         |
| `interaction`| `{ interactions: InteractionResult[] }` | Drug interaction check |
| `done`       | `{}`                              | End-of-stream sentinel       |
| `error`      | `{ message: string }`            | Error during streaming       |

### AI endpoints

| Endpoint                                  | Feature                    | Gate component      |
|-------------------------------------------|----------------------------|---------------------|
| `POST /api/doctor/ai/patient-brief`       | Patient context brief      | `PatientBriefStream` |
| `POST /api/doctor/ai/soap-generate`       | SOAP note generation       | `AISOAPStream`       |
| `POST /api/doctor/ai/drug-interactions`   | Drug interaction checking   | `DrugInteractionPanel` |
| `POST /api/doctor/ai/discharge-summary`   | Discharge summary          | `DischargePanel`     |

### HITL gate: `AIOutputReview`

Wraps any AI-streamed output. Shows a "AI-generated — review required"
badge, a streaming text area, and Accept / Reject buttons. No downstream
mutation fires until Accept is clicked. Used by SOAP generation, drug
interactions, and discharge summaries.

### Demo mode

When `ANTHROPIC_API_KEY` is unset, `app.ai.demo_client.DemoClient` serves
deterministic canned responses that mimic the real SSE event shapes. The
frontend cannot tell the difference — all demos "just work" without an API
key.

---

## 12. Notifications & clinical templates (Phase 5)

### In-app notifications

Polling-based (not WebSocket) for MVP simplicity:

- `GET /api/doctor/notifications` — returns last 20, sorted by `created_at` desc.
- `PATCH /api/doctor/notifications/{id}/read` — mark single notification read.
- `POST /api/doctor/notifications/read-all` — mark all read.
- React Query `refetchInterval: 30_000` on `["doctor", "notifications"]`.

Notification types and their action URLs:

| Type                   | Meaning                           | Links to                           |
|------------------------|-----------------------------------|------------------------------------|
| `COUNTERSIGN_NEEDED`   | A note requires senior sign-off   | `/doctor/patients/{pid}` (canvas)  |
| `QUEUE_ARRIVAL`        | Patient arrived in waiting room   | `/doctor/queue`                    |
| `DISCHARGE_PENDING`    | IPD patient ready for discharge   | `/doctor/ipd/{admissionId}`        |

The `NotificationBell` component in `DoctorHeader` shows an unread-count
badge (capped at 99+), a popover dropdown with the 10 most-recent items,
and mark-read / mark-all-read actions.

### Specialty clinical templates

29 templates across 17 specialties (CARDIOLOGY, GENERAL_MEDICINE,
ORTHOPAEDICS, PAEDIATRICS, PULMONOLOGY, GASTROENTEROLOGY, NEUROLOGY,
ENDOCRINOLOGY, OBSTETRICS, NEPHROLOGY, PSYCHIATRY, EMERGENCY, GENERAL,
etc.).

- `GET /api/doctor/templates` — list all (optional `?specialty=` filter).
- `GET /api/doctor/templates/{id}` — single template detail.

Each template provides pre-filled `subjective`, `objective`, `assessment`,
`plan` fields. The `TemplateSelector` in `SOAPEditor` shows a searchable,
filterable floating panel. Selecting a template requires a confirmation
dialog before overwriting the current SOAP draft.

---

## 13. Voice dictation

`VoiceDictation` (`components/doctor/notes/VoiceDictation.tsx`) uses the
Web Speech API (`webkitSpeechRecognition`) for real-time speech-to-text.

- Activated per-section in the SOAP editor (S/O/A/P).
- Transcribed text is **appended** to the active section (never replaces).
- Falls back gracefully when the browser doesn't support the API — the
  "Voice" mode button is hidden entirely.
- Language: defaults to `en-IN` for Indian English medical terminology.

---

## 14. Patient Lifecycle Modules

These modules complete the end-to-end hospital lifecycle for patients.
All backend models use portable types (`sa.Uuid`, `sa.JSON`, `sa.String`,
`sa.Float`) for SQLite/PostgreSQL compatibility.

### 14.1 Data models (migration: `0002_patient_lifecycle_tables`)

| Model                    | Table                    | Purpose                                      |
|--------------------------|--------------------------|----------------------------------------------|
| `Encounter`              | `encounters`             | Links patient, doctor, hospital for a visit   |
| `ConsultationNote`       | `consultation_notes`     | SOAP notes with patient-visible summary       |
| `Diagnosis`              | `diagnoses`              | ICD-10 coded diagnoses per encounter          |
| `LabReport`              | `lab_reports`            | Panel-level lab reports (CBC, Lipid, etc.)    |
| `LabResultItem`          | `lab_result_items`       | Per-test results with LOINC codes + ranges    |
| `LabReportSummary`       | `lab_report_summaries`   | AI-generated bilingual summaries              |
| `Prescription`           | `prescriptions`          | Digital prescriptions with refill tracking    |
| `PrescriptionItem`       | `prescription_items`     | Individual drugs on a prescription            |
| `PrescriptionFulfillment`| `prescription_fulfillments` | Pharmacy dispensing pipeline              |
| `RefillRequest`          | `refill_requests`        | Patient-initiated refill requests             |
| `Invoice`                | `invoices`               | Billing invoices per patient                  |
| `InvoiceLineItem`        | `invoice_line_items`     | Itemized charges (consultation, lab, etc.)    |
| `Payment`                | `payments`               | Payment events (cash, card, UPI, insurance)   |
| `Notification`           | `notifications`          | Multi-channel notifications (in-app + SMS)    |

### 14.2 Lab Reports

**Status lifecycle**: `processing` → `results_entered` → `released` → `viewed`.

Backend:
- Service: `app/services/lab_report_service.py`
- Router: `GET /api/lab-reports/patient/{id}`, `GET /api/lab-reports/{id}`,
  `POST /api/lab-reports/{id}/viewed`, `GET /api/lab-reports/patient/{id}/trending`

Frontend: `app/(portal)/portal/reports/page.tsx`
- List view: report cards with status badges, critical value indicators.
- Detail view: result items table with reference ranges, color-coded status
  (normal/low/high/critical), AI summary card.
- Auto-marks `released` reports as `viewed` on click.

### 14.3 Prescriptions & Pharmacy

**Prescription lifecycle**: `draft` → `active` → `expired` | `cancelled`.
**Fulfillment pipeline**: `pending` → `dispensing` → `ready` → `collected`.
**Refill lifecycle**: `pending` → `approved` | `rejected`.

Backend:
- Service: `app/services/prescription_service.py`
- Patient routes: `GET /api/prescriptions/patient/{id}`,
  `GET /api/prescriptions/{id}`, `POST /api/prescriptions/{id}/refill-request`
- Pharmacy routes: `GET /api/pharmacy/queue`,
  `PATCH /api/pharmacy/fulfillments/{id}/status`

Frontend:
- Patient page: `app/(portal)/portal/prescriptions/page.tsx` — list/detail
  with refill request button, fulfillment status tracking, refill history.
- Pharmacy portal: `app/(admin)/pharmacy/page.tsx` — enhanced with
  "Prescription Queue" tab for the fulfillment pipeline (pending → dispensing
  → ready → collected state machine).

### 14.4 Billing & Payments

**Invoice lifecycle**: `unpaid` → `partial` → `paid`.

Backend:
- Service: `app/services/billing_service.py`
- Router: `GET /api/billing/patient/{id}`, `GET /api/billing/{id}`,
  `GET /api/billing/patient/{id}/summary`

Frontend: `app/(portal)/portal/billing/page.tsx`
- Summary cards: total billed, total paid, outstanding, unpaid count.
- Invoice list with status badges (paid/partial/unpaid).
- Invoice detail: line items table, financial breakdown (subtotal, discount,
  tax, total, paid, outstanding), payment history.

### 14.5 Notifications

**Event types**: `appointment_confirmed`, `appointment_reminder`,
`appointment_cancelled`, `lab_report_released`, `critical_lab_value`,
`prescription_ready`, `refill_approved`, `refill_rejected`,
`invoice_generated`, `payment_recorded`, `discharge_summary_ready`,
`general_message`.

Backend:
- Service: `app/services/notification_service.py`
- Router: `GET /api/notifications/{user_id}`,
  `GET /api/notifications/{user_id}/unread-count`,
  `POST /api/notifications/{id}/read`,
  `POST /api/notifications/{user_id}/read-all`

Frontend: `app/(portal)/portal/notifications/page.tsx`
- Event-type icons and color coding.
- Mark read / mark all read actions.
- Unread indicator dot + count.
- 30-second polling refetch.
- Notification badge on patient dashboard header (links to full page).

### 14.6 Patient Dashboard Enhancements

`app/(portal)/portal/page.tsx` now includes:
- Health Score ring + AI summary (existing).
- Vitals snapshot (existing).
- Upcoming appointments (existing).
- Active medications (existing).
- **Pending bills widget** — billing summary with outstanding alert.
- **Recent lab reports widget** — latest 3 reports with critical indicators.
- **Active prescriptions widget** — active Rx with refill count + fulfillment status.
- **Notification badge** — unread count in header with link to notifications.
- **Quick access grid** — 8-item grid linking to all portal sections.

### 14.7 Portal Navigation

`PatientSidebar` (May 2026) links: Dashboard / Vitals / Medications /
Prescriptions / Lab Reports / Appointments / Billing.

Profile + Notifications were intentionally removed from the sidebar
in May 2026 — the header's user-chip dropdown now owns
Profile/Logout and the bell icon next to it owns Notifications, so
the sidebar stays focused on clinical record types. This matches
the staff portals' "dropdown + bell" header pattern.

The header also hosts the caregiver `ProfileSwitcher` chip
(see §19.7) and the sticky `ManagingBanner` (see §19.11) renders
just below the header when a dependent context is active.

---

## 15. Nurse Station

### 15.1 Auth & Guard

- Role `"nurse"` in `StaffRole` type, `AdminGuard` STAFF_ROLES, `StaffLoginResponse`.
- Demo credential: `nurse / nurse123` → MSW handler returns `role: "nurse"`, `displayName: "Head Nurse Anjali"`.
- `AdminGuard allow={["nurse"]}` on `/nurse` page — same redirect-to-login pattern as all staff portals.
- Staff-login page: `PORTAL_ROLES.nurse`, `PORTAL_ICON.nurse` (HeartPulse), `inferPortalFromNext("/nurse")`.
- Staff-portal hub: nurse card between pharmacy and grievance.
- `PortalHeader` extended: `PORTAL_ICONS.nurse`, role label `"Nursing Staff"`.

### 15.2 Page: `(admin)/nurse/page.tsx`

Ward-centric dashboard with three tabs:

| Tab | Content |
|---|---|
| Ward Overview | Table of assigned patients — bed, name, ward, diagnosis, doctor, last vitals + overdue flag |
| My Tasks | Priority-sorted nursing task list with complete-task mutation |
| Vitals Log | Recent vitals timeline sorted by recording time, BP/HR/SpO₂/Temp per patient |

Top: four metric cards — Patients Assigned, Vitals Overdue, Tasks Pending, Discharges Ready.
Auto-refetches every 30 s (same cadence as operations dashboard).

### 15.3 API & MSW

- `nurseApi.dashboard()` → `GET /api/nurse/dashboard` → `NurseDashboardData`
- `nurseApi.recordVitals(admissionId, vitals)` → `POST /api/nurse/admissions/:id/vitals`
- `nurseApi.updateTask(taskId, status)` → `PATCH /api/nurse/tasks/:id`
- MSW handler returns 8 mock patients across 3 wards + 8 tasks at mixed priorities/statuses.
- Backend nurse router does not exist yet — MSW mocks only.

### 15.4 i18n

Full `nurse` section in `en.ts` and `hi.ts`: eyebrow, title, subtitle, ward labels, task
status/priority, metric labels, vitals form fields, tab names.

---

## 16. Logo System

### 16.1 `LogoMark` Component (`components/ui/LogoMark.tsx`)

Reusable SVG logo replacing the Heart icon previously used as a brand placeholder.

- **`LogoMark`** — icon-only variant with `size` prop (`sm | md | lg | xl`).
  Dark circle, red medical cross, white "R" and "H" letterforms.
- **`LogoFull`** — icon + "REGENCY HEALTH" text + "BHAROSE KA SPECIALIST" tagline.

### 16.2 Locations Updated

| File | What changed |
|---|---|
| `Navbar.tsx` | Desktop: `LogoMark` + styled brand text; mobile: "RH" |
| `loading.tsx` | Animated `LogoMark` replaces Heart spinner |
| `PortalSidebar.tsx` | Patient info section uses `LogoMark` |
| `portal/login/page.tsx` | Login card header uses `LogoMark` + brand text |
| `doctor/prescriptions/[id]/print/page.tsx` | Prescription letterhead uses `LogoMark` |

---

## 17. Aria AI Chatbot

Rebuilt in May 2026 as a LangGraph + OpenAI GPT-4o-mini chatbot with
vectorless BM25 RAG, voice (STT/TTS), DPDP consent gating, and an in-chat
doctor appointment booking flow.

### 17.1 Stack

| Layer | Library / Service |
|---|---|
| Conversation graph | `langgraph` 0.1+, `langchain-core` 0.2+ |
| LLM | OpenAI `gpt-4o-mini` (200-token cap) |
| Retrieval | `langchain-community` BM25Retriever + `rank-bm25` |
| STT | OpenAI `whisper-1` |
| TTS | OpenAI `tts-1` voice `nova` (mp3, base64) |
| Browser voice | Web Speech API (Chrome / Edge / Safari ≥ 14.5) |
| Language detect | `langdetect` (en/hi/ta/te/bn/mr supported) |

### 17.2 LangGraph Flow

```
Entry → detect_language → classify_intent
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                     ▼
    emergency_node       off_scope?            requires_consent?
         │               scope_guard            consent_node
         │                    │                     │
         │                   END              parse_consent
         │                                          │
         │                                 ┌────────┴────────┐
         │                              consented?       refused?
         │                                 │              scope_guard
         │                                 ▼
         └──────────────► retrieve_context
                               │
                        generate_response
                               │
                              END
```

Nodes live in `backend/app/aria/nodes.py`. The compiled graph is cached at
module level in `backend/app/aria/graph.py:build_aria_graph()`.

### 17.3 Vectorless RAG

Source of truth: `backend/knowledge_base/regency_knowledge.md` (~18 chunks).
Each chunk is delimited by `---` and carries `CHUNK_ID`, `INTENT`,
`KEYWORDS`, `TRIGGERS`, `LANG_ALIASES` frontmatter parsed in
`retriever._load_documents()`.

Retrieval is a 4-tier waterfall (`retriever.retrieve()`):

1. **Emergency hard-route** — intent == "emergency" returns
   `RH-EMERGENCY-001` verbatim. Zero BM25.
2. **Trigger phrase match** — substring-matches the user query against each
   chunk's `TRIGGERS` list. Short-circuits BM25 when a curated phrase hits.
3. **Intent filter** — narrows the search pool to chunks whose `INTENT`
   list contains the predicted intent.
4. **BM25** — scores the filtered subset; top-k=3 joined and trimmed to
   `MAX_CONTEXT_CHARS = 1200`.

`LANG_ALIASES` (Hindi / Hinglish keywords) are concatenated into each
chunk's BM25 body so multilingual queries hit the same chunks as English
ones — no translation step required.

### 17.4 Token Budget

| Flow | System | Context | History | User | Total | Budget |
|---|---|---|---|---|---|---|
| Intent classify | 0 | 0 | 0 | ~60 | ~65 | ≤ 100 |
| RAG response | ~280 | ≤ 400 | ≤ 80 | ≤ 50 | ≤ 810 | ≤ 800 |
| TTS | N/A | N/A | N/A | ≤ 500 chars | — | — |
| Consent / scope guard | 0 | 0 | 0 | 0 | 0 | 0 |
| Emergency | 0 | 0 | 0 | 0 | 0 | 0 |

Zero-LLM paths return from the `CONSENT_TEMPLATES`, `SCOPE_GUARD`,
`EMERGENCY_RESPONSE`, and `GREETINGS` tables in
`backend/app/aria/prompts.py`. They never hit the OpenAI API.

### 17.5 Voice Conversation Flow

```
User taps mic -> useAriaVoice.startListening() (Web Speech API)
   -> SpeechRecognition.onresult fills chat input live
   -> SpeechRecognition.onend -> useAriaChat.sendMessage(text, voice=true)
   -> POST /api/aria/chat with voice_response=true
   -> backend run_chat -> graph.invoke -> aria.tts.text_to_speech
   -> { response, audio_base64 } -> useAriaVoice.playAudio(base64)
```

STT and TTS are independent — text chat works without voice, voice
gracefully degrades to text-only on Firefox (the mic button is hidden when
`isSupported === false`).

### 17.6 DPDP Compliance

* **Session-only storage** — `session_id` lives in `sessionStorage`, never
  `localStorage`. Consent flag and language preference follow the same rule.
* **Consent gate** — appointment / billing intents that surface PII route
  through `consent_node` first. `parse_consent_node` blocks progression
  until the user replies affirmatively.
* **No server-side history** — the LangGraph state is rebuilt from the
  HTTP request body on every turn. The backend persists no chat logs.
* **Booking-time consent** — `/api/aria/booking/confirm` re-checks
  `consent_given` and refuses to write to the DB if false.

### 17.7 In-Chat Appointment Booking

Aria's booking flow is a 3-step guided card inside the chat panel
(`frontend/components/aria/BookingFlow.tsx`):

1. **Search** — specialty + city → `POST /api/aria/booking/search`.
2. **Slots** — doctor + date → `GET /api/aria/booking/slots`.
3. **Confirm** — name + phone + chief complaint →
   `POST /api/aria/booking/confirm`. Creates a guest `Patient` row keyed
   by phone when no JWT is present.

A short `ARIA-XXXXXXXX` booking reference is returned and surfaced in the
chat transcript so the patient can quote it on the helpline.

### 17.8 New Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/aria/chat` | LangGraph chat turn (+ optional TTS) |
| `POST` | `/api/aria/transcribe` | Whisper STT for voice input |
| `GET`  | `/api/aria/health` | Readiness probe (chunks loaded + model) |
| `POST` | `/api/aria/booking/search` | Search doctors for in-chat picker |
| `GET`  | `/api/aria/booking/slots` | List slots for doctor + date |
| `POST` | `/api/aria/booking/confirm` | Create guest patient + book |
| `POST` | `/api/aria/chat-stream` | **Deprecated** — legacy SSE chat |
| `POST` | `/api/aria/triage` | Rule-based triage (doctor portal) |

### 17.9 New Configuration

| Env var | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | `""` | Empty → fallback stub responses |
| `OPENAI_MODEL` | `gpt-4o-mini` | LLM used for chat + intent |
| `ARIA_MAX_TOKENS` | `200` | Response cap per chat turn |
| `ARIA_TEMPERATURE` | `0.3` | Low temperature for factual replies |
| `ARIA_KNOWLEDGE_PATH` | `knowledge_base/regency_knowledge.md` | RAG source |

### 17.10 New Component Tree

```
frontend/components/aria/
├── AriaWidget.tsx        FAB + slide-up panel (replaces legacy widget)
├── AriaChat.tsx          Transcript + input bar orchestrator
├── AriaIcon.tsx          Futuristic "Neural Pulse" SVG (4 states)
├── AriaBubble.tsx        User/aria/system message bubble + TTS replay
├── AriaVoiceButton.tsx   Mic toggle (hidden when STT unsupported)
├── ConsentDialog.tsx     Inline DPDP consent card
├── LanguageSelector.tsx  EN / HI / TA / TE / BN / MR picker
├── BookingFlow.tsx       3-step in-chat booking
├── useAriaChat.ts        Chat state + POST /aria/chat mutation
└── useAriaVoice.ts       Web Speech STT + base64 MP3 playback
```

### 17.11 Debugging

| Symptom | Look at |
|---|---|
| Aria returns off-scope replies for valid queries | Add a trigger phrase or KEYWORD to the matching chunk in `regency_knowledge.md`. |
| BM25 returns the wrong chunk | Inspect `KEYWORDS` and `INTENT` metadata; intent filter narrows the pool before BM25. |
| Voice mic not visible | `isSupported === false` — likely Firefox or Safari < 14.5. By design. |
| TTS silent | Inspect `audio_base64` in Network tab. Empty string ⇒ either `voice_response: false` or OpenAI TTS failed (silently returns `""`). |
| Token budget exceeded | Verify `conversation_history` is capped at 4 turns by `useAriaChat.sendMessage`. |
| Consent dialog reappears every turn | `aria_consent` flag in `sessionStorage` — clear may have failed. |
| In-chat booking returns "consent required" | `consent_given` was false in the POST; surface the consent dialog before retrying. |
| Knowledge base seems empty | `GET /api/aria/health` → `chunks_loaded` should be > 0. If 0, `ARIA_KNOWLEDGE_PATH` is misconfigured or the markdown file is malformed. |

---

## 18. Patient Address & DPDP Consent (May 2026)

Patient onboarding captures an Indian postal address plus three explicit
consents to comply with India's **Digital Personal Data Protection
(DPDP) Act 2023** and **IT Act 2000**.

### 18.1 Address fields (discrete columns on `patients`)

| Column | Type | Notes |
|---|---|---|
| `address_line1` | VARCHAR(200) | House / Flat / Building |
| `address_line2` | VARCHAR(200) | Town / Village / Area |
| `landmark`      | VARCHAR(200) | Optional, last-mile aid |
| `city`          | VARCHAR(100) | Drives facility routing |
| `state`         | VARCHAR(100) | |
| `country`       | VARCHAR(100) | Defaults to `"India"` in app code |
| `pincode`       | VARCHAR(10)  | 6-digit Indian PIN validated client + server |

Discrete columns (not a JSON blob) so we can later query by city/pincode
for analytics + dispatch routing.

### 18.2 DPDP consent columns

| Flag | Column(s) | When required |
|---|---|---|
| Data processing | `consent_data_processing` + `_at` | **Required** for sign-up — backend raises 400 if false |
| Marketing | `consent_marketing` + `_at` | Optional — toggleable from profile |
| ABDM sharing | `consent_abdm_sharing` + `_at` | Optional — takes effect once ABHA ID is linked |
| Policy version | `consent_policy_version` | Pinned per `app/schemas/patient.py:DPDP_POLICY_VERSION` |

The `_at` timestamps create the audit trail that DPDP §6 requires to
prove *when* consent was captured. Bumping `DPDP_POLICY_VERSION` after
material wording changes lets a future "show me what I agreed to" view
render the historical copy correctly.

### 18.3 Flow

```
/portal/register
   ↓ (3 checkboxes — none pre-ticked per DPDP §6)
POST /api/auth/patient/register
   ↓ auth_service.register_patient
   ├─ raise ValueError if !consent_data_processing
   ├─ create User
   └─ create Patient row with address + 3 consent flags + timestamps
        + consent_policy_version = "2026-05-v1"

/portal/profile  (post-onboarding)
   ↓ marketing / ABDM toggles
PATCH /api/patients/me/profile
   ↓ patient_service.update_profile
   └─ when a consent flag flips, stamp the matching `_at` column
```

### 18.4 Files added/modified

| Area | File | Change |
|---|---|---|
| Migration | `alembic/versions/0007_patient_address_and_consents.py` | New |
| Model | `app/models/patient.py` | +7 address columns, +7 consent columns |
| Schema | `app/schemas/patient.py` | `PatientAddress`, `PatientConsents`, `DPDP_POLICY_VERSION`, fields on profile + update |
| Schema | `app/schemas/auth.py` | `PatientRegisterRequest` + address + 3 consents + pincode validator |
| Service | `app/services/auth_service.py` | Reject if no data-processing consent; persist consents with timestamps |
| Service | `app/services/patient_service.py` | Trim address text fields; stamp `_at` columns when flags flip |
| Frontend | `lib/api.ts` | `PatientAddressInput`, fields on `PatientRegisterRequest` / `PatientProfileUpdate` / `PatientProfile`, `toPatientProfile` extended |
| Frontend | `app/(portal)/portal/register/page.tsx` | Address + Consent sections, validation, body shape |
| Frontend | `app/(portal)/portal/profile/page.tsx` | Address + Consent edit fieldsets, prefill from saved values |
| i18n | `lib/i18n/en.ts` + `hi.ts` | `portal.address.*` + `portal.consent.*` namespaces |

### 18.5 Compliance reminders for future work

* **DPDP §6 — Free, informed, unambiguous consent.** Don't pre-tick any
  consent box. Don't bundle separate purposes into one checkbox.
* **DPDP §11 — Right to access.** When we ship the "see what I agreed
  to" view, render the copy corresponding to `consent_policy_version`,
  not the current copy.
* **DPDP §12 — Right to correction & erasure.** Marketing + ABDM toggles
  already self-serve. Withdrawing data-processing consent must route
  through a dedicated account-deletion flow (TODO — out of scope for
  this PR).
* **IT Act §43A — Reasonable security practices.** Address columns are
  not classed as "sensitive personal data" but the schema treats them
  as such for audit purposes (no logs print the values).
* **NABH patient-privacy clause.** All consent timestamps are part of
  the audit log that NABH inspectors review.

---

## 19. Caregiver Subsystem (May 2026)

Lets an adult portal user manage one or more **dependents** — children
under 18, elderly parents, spouses, or court-appointed wards — from a
single account, with DPDP-Act-2023-compliant consent capture and a full
audit trail.

### 19.1 Architecture decision — dependents reuse the Patient table

Dependents are **regular Patient rows with `user_id` nullable**, joined
to the caregiver via a new `caregiver_relationships` link table.

Rationale:
* Dependents need every clinical surface a self-managed patient does
  (vitals, appointments, lab reports, prescriptions, billing, AI
  health-score pipeline, Aria booking). Building a parallel
  `DependentProfile` model would have meant three-times the code and
  ongoing dual-maintenance.
* `Patient.user_id` was already nullable (Aria's guest-booking path
  uses it), so the schema change is free.

### 19.2 Schema (migrations 0009 + 0010)

| Table | Purpose |
|---|---|
| `caregiver_profiles` | 1:1 with `users`. Lazily created on first "Manage a Dependent" click. Holds `is_caregiver`, `caregiver_verified`, `max_dependents_allowed` (default 5), pinned `agreement_version`. |
| `caregiver_relationships` | Many-to-many between caregivers and dependents. Carries the 9 permission flags + DPDP consent fields (`consent_method`, `consent_granted_at`, `consent_ip_address`, `consent_policy_version`) + status + expiry. Unique `(caregiver_profile_id, dependent_patient_id)`. |
| `caregiver_audit_log` | Append-only. Every mutating endpoint writes a row via `caregiver_service.write_audit()`. |
| `dependent_linked_devices` | Per-dependent extra phones for OTP routing + reminders. Partial unique index enforces "at most one active primary phone per dependent". |

**Migration 0010 (May 26 hotfix)** relaxes `patients.user_id` to
`NULL`-able and backfills the column for every row referenced as a
`dependent_patient_id`. Background:

* The original `add_dependent` implementation reused the caregiver's
  `User` row when the dependent's phone happened to match (a common
  case for `parent_of_minor` — parents enter their own phone as the
  contact). That created two `Patient` rows sharing one `user_id`,
  which crashed `auth_service`'s 1:1 lookups
  (`scalar_one_or_none() → MultipleResultsFound`).
* Fix is layered: (1) `caregiver_service.add_dependent` never
  reuses the caregiver's `User`; (2) `auth_service` resolves the
  self-Patient with `order_by(created_at.asc()).limit(1).scalars()
  .first()` — the oldest Patient always wins, which is always the
  caregiver's self-row; (3) `patients.user_id` is nullable so
  dependents without their own login can exist as data rows only;
  (4) the dependent's contact phone now lives in
  `Patient.emergency_contact["phone"]` so the consent OTP flow can
  still reach them.

### 19.3 Permission flags (9 booleans)

Per the spec §5, every relationship row carries 9 independent permission
flags. Defaults are applied by relationship type per the
`DEFAULT_PERMISSIONS` table in `app/models/caregiver.py`:

| Permission | parent_of_minor | adult_child_of_elder | legal_guardian | spouse_caregiver |
|---|:-:|:-:|:-:|:-:|
| `can_view_records` | ✅ | ✅ | ✅ | ✅ |
| `can_book_appointments` | ✅ | ✅ | ✅ | ✅ |
| `can_manage_medications` | ✅ | ✅ | ✅ | ✅ |
| `can_manage_devices` | ✅ | ✅ | ✅ | ✅ |
| `can_update_profile` | ✅ | ✅ | ✅ | ✅ |
| `can_link_abha` | ✅ | ✅ | ✅ | ✅ |
| `can_download_reports` | ✅ | ✅ | ✅ | ✅ |
| `can_view_billing` | ❌ | ✅ | ✅ | ✅ |
| `can_share_records` | ❌ | ❌ | ✅ | ❌ |

### 19.4 Flow

```
Caregiver clicks "Add dependent" in header switcher
  ↓
GET  /api/caregiver/profile      ← idempotent — creates row if needed
  ↓
POST /api/caregiver/relationships
  ↓ creates Patient + relationship (status=pending_consent)
  ↓ returns { relationship_id, requires_otp, otp_target_phone (masked) }
  ↓
POST /api/caregiver/consent/request-otp
  ↓ generates 6-digit OTP, caches 5 min, logs to stdout
  ↓ in dev mode also returns `dev_otp` in response so QA can finish
  ↓
POST /api/caregiver/consent/verify-otp
  ↓ flips status → active, stamps consent_granted_at + ip + method
  ↓ writes audit row (action="consent.granted")
```

### 19.5 OTP / SMS — MVP vs production

The MVP runs without an SMS gateway. `caregiver_service.request_consent_otp`:
1. Generates a 6-digit OTP via `secrets.randbelow`.
2. Caches `(relationship_id, phone) → {code, expires_at}` in an
   in-memory dict guarded by `asyncio.Lock`.
3. Logs the generation event (masked phone, never the code) at INFO.
4. Returns the code in the API response **only** when
   `APP_ENV=development` (set by env). Production builds return `null`.

For production: swap the in-memory dict for Redis (keyed identically),
and dispatch the SMS via the existing notification stub. Both swaps are
single-file changes.

### 19.6 New endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET`    | `/api/caregiver/profile` | Idempotent get-or-create |
| `GET`    | `/api/caregiver/dependents` | List all dependents the user manages |
| `GET`    | `/api/caregiver/dependents/{patient_id}` | Full dependent details |
| `PATCH`  | `/api/caregiver/dependents/{patient_id}` | Update (gated on `can_update_profile`) |
| `POST`   | `/api/caregiver/relationships` | Create a new dependent + relationship |
| `DELETE` | `/api/caregiver/relationships/{id}` | Self-revoke a relationship |
| `POST`   | `/api/caregiver/consent/request-otp` | Generate + cache OTP |
| `POST`   | `/api/caregiver/consent/verify-otp` | Verify + flip to active |
| `POST`   | `/api/caregiver/session/switch-context` | Validate a tab's active context |

### 19.7 Frontend integration

| Surface | Behaviour |
|---|---|
| `ProfileSwitcher` in `PatientHeader` | Dropdown with self + each active dependent + "+ Add dependent" / "Manage all". Auto-hides when the user has no dependents (replaces with a discreet "Manage someone" chip on caregiver paths). |
| Zustand store | New `activeDependentId` + `activeDependentName` fields persisted via the existing `persist` middleware. Wiped on `clearAuth`. |
| `/portal/caregiver/dependents` | List of dependents with status pills + open CTA. |
| `/portal/caregiver/dependents/add` | 4-step wizard: relationship type → details → OTP consent → done. |
| `/portal/caregiver/dependents/[id]` | Profile view + 9-permission card + inline edit (gated). |

### 19.8 DPDP / IT Act compliance

* **§6 — Free, specific consent.** Caregiver enters OTP shared by the
  dependent → relationship goes active and stamps `consent_granted_at` +
  `consent_ip_address` + `consent_method="otp_dependent_phone"`.
* **§9 — Children's data.** Minor types (`parent_of_minor`,
  `guardian_of_minor`) reject creation when the dependent's calculated
  age ≥ 18. Auto-expiry stamped on the 18th birthday for parent flows.
* **§8(6) — Auditability.** Every mutation goes through
  `write_audit()` which writes an append-only `caregiver_audit_log`
  row with IP, UA, session, action, and a JSON detail blob.
* **§11 — Withdrawal.** `DELETE /caregiver/relationships/{id}` flips
  status to `revoked` and stamps the reason. The dependent's Patient
  row, vitals, appointments, etc. all stay intact (the data belongs to
  the data principal, not the caregiver).
* **Policy versioning.** Every relationship pins
  `consent_policy_version` (current = `2026-05-v1` from
  `app/schemas/patient.py:DPDP_POLICY_VERSION`).

### 19.9 Out-of-scope for MVP (stubbed with TODOs)

| Area | Stub | Production work |
|---|---|---|
| Aadhaar OTP for minors (§3.2) | Free-text DOB only | UIDAI integration with last-4-stored masking |
| ABDM / ABHA linking | UI hook only | Full ABDM gateway integration per spec §10 |
| Document upload (court order / birth cert) | URL stub field | S3 presigned-URL upload pipeline |
| Real DLT-registered SMS | Console log + dev_otp in response | MSG91 / Exotel + DLT template approval |
| Admin review panel | Manual DB flip | Admin dashboard for pending relationships |
| Minor-turns-18 cron | Pre-computed `expires_at` | APScheduler job per spec §6.7 |
| Annual re-consent ping | (none) | APScheduler job to email/SMS reminders |
| `dependent_linked_devices` UI | Schema + table exist | Add/verify/remove screens per spec §9 |

### 19.10 Debugging

| Symptom | Look at |
|---|---|
| ProfileSwitcher not showing | Patient is signed in but has no dependents — discreet "Manage someone" chip shows instead. Confirm `GET /caregiver/dependents` returns `[]`. |
| OTP never appears in dev | Check `APP_ENV` is `development` in `.env`. The `dev_otp` field on `ConsentOtpResponse` is null otherwise. |
| 403 "No active caregiver relationship" | Status is still `pending_consent`. The frontend must call `/consent/verify-otp` to flip it to `active` before the dependent profile endpoints succeed. |
| Patient row appears in `/api/doctors` search etc. | Expected — dependents are real Patient rows. Any feature that lists patients (admin search, ops dashboard) sees them. To filter dependents out, join on `caregiver_relationships.dependent_patient_id`. |
| Address bar shows `/portal/caregiver/...` but ProfileSwitcher still says "My Profile" | The `activeDependentId` only changes when the user explicitly picks a dependent from the dropdown; visiting the URL directly doesn't switch context. By design. |

### 19.11 Acting-for context wiring (May 26)

The "I am caregiver A acting as dependent X" context flows end-to-end
via three coordinated pieces:

| Layer | Mechanism |
|---|---|
| Frontend store | `useAppStore` carries `activeDependentId` / `activeDependentName`. Set by `ProfileSwitcher.switchToDependent()`. Reset on `clearAuth()` and on the "Back to my profile" button in `ManagingBanner`. |
| Frontend API client | `request()` and `requestWithMeta()` in `lib/api.ts` read `state.activeDependentId` on every call and attach `X-Acting-For: <uuid>` automatically. Omitted for paths starting with `/caregiver/` (those endpoints always run against the caller's own identity, never a dependent). |
| Backend dependency | `get_active_patient_id` reads `X-Acting-For`, validates that the caller owns an `active` relationship with the target patient (via `_load_active_relationship_by_patient`), and returns the dependent's UUID. Header absent → returns the JWT's own `patient_id`. |

**Endpoints that respect the header** — every `/api/patients/me/*` route
(`/me`, `/me/dashboard`, `/me/vitals`, `/me/medications`, `/me/records`,
`/me/appointments`, `/me/profile`, `/me/ai-insights/regenerate`) and
`/api/appointments/mine` + `POST /api/appointments`. They use
`Depends(get_active_patient_id)` instead of reading `user.patient_id`
directly.

**Endpoints that do NOT (yet) respect the header** — anything that
takes `patient_id` in the URL path (`/billing/patient/{id}/*`,
`/lab-reports/patient/{id}/*`, `/prescriptions/patient/{id}`). The
frontend compensates by reading `activeDependentId ?? patientId` from
the store before composing the URL — see the prescriptions / billing /
reports / dashboard pages.

**Cache slot per context** — every `["portal", *]` React Query key has
`acting ?? "self"` appended (see §5 "Caregiver-context scoping"). The
prescriptions / billing / lab-reports keys naturally include
`patientId`, which is itself `acting ?? selfPatientId`, so they also
get one cache slot per profile.

**UX affordances**

* `ProfileSwitcher` (header) — dropdown to swap profiles. On select it
  also invalidates `["portal"]`, `["billing"]`, `["lab-reports"]`,
  `["prescriptions"]`, `["notifications"]`, `["appointments"]` then
  routes to `/portal` for a clean re-mount.
* `ManagingBanner` (sticky amber strip under the header) — only
  rendered when `activeDependentId` is set. Shows "You're managing
  X — every page below shows their records." with a one-click "Back
  to my profile" button.

**Why this design**

A header-based context switch keeps every existing `/me/*` endpoint
URL unchanged. Without it we'd have to ship a parallel
`/dependents/{id}/*` endpoint family — three-times the route surface
and two paths to keep in sync. The trade-off is that paths embedding
`patient_id` in the URL still need explicit handling on the frontend
side; the alternative was a breaking URL change to the billing / lab
/ prescriptions APIs.
