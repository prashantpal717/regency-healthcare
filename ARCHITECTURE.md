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
│   │   ├── dependencies.py          FastAPI DI for auth (CurrentUser, role gates)
│   │   ├── redis_client.py          Real Redis or in-memory fallback
│   │   ├── ai/                      LLM client factory (Anthropic + Demo) + prompts
│   │   ├── middleware/              request-id, audit log, consent enforcement
│   │   ├── models/                  ORM tables (User, Patient, Doctor, …)
│   │   ├── schemas/                 Pydantic request / response models
│   │   ├── services/                Business logic — routers stay thin
│   │   ├── routers/                 HTTP routes per domain
│   │   └── tasks/                   APScheduler background jobs (metric jitter)
│   ├── alembic/                     Migrations (one initial schema + per-feature add)
│   ├── seed.py                      Demo data loader — `make seed` runs this
│   └── tests/
│
├── frontend/                        Next.js 14 (App Router) + TS + Tailwind
│   ├── app/                         Route groups by audience
│   │   ├── (public)/                Marketing + appointments + staff-login
│   │   ├── (portal)/                Patient portal — needs patient JWT
│   │   ├── (admin)/                 Operations / Co-Pilot / Pharmacy / Grievance
│   │   └── (doctor)/                Doctor's portal — queue, canvas, IPD, schedule
│   ├── components/
│   │   ├── layout/                  Navbar, Footer, AdminGuard, PortalHeader
│   │   ├── doctor/                  All doctor-portal feature components
│   │   ├── aria/                    Patient-facing AI chatbot
│   │   ├── doctors/                 Public doctor cards
│   │   └── ui/                      Headless primitives (button, card, dialog…)
│   ├── lib/
│   │   ├── api.ts                   Typed API client + every domain type
│   │   ├── store.ts                 Zustand store (auth + locale + UI flags)
│   │   ├── utils/sse.ts             POST-based SSE consumer for streaming AI
│   │   ├── i18n/                    EN + HI dictionaries; useI18n() hook
│   │   └── hooks/                   useToast, useRequireAuth, useI18n
│   └── mocks/                       MSW handlers — frontend works without backend
│
├── docker-compose.yml               Postgres, Redis, Meilisearch, backend, frontend
├── Makefile                         dev / seed / migrate / test / lint / logs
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
from app.dependencies import get_current_user, get_current_doctor, get_current_admin

@router.get("/me")
async def me(user: CurrentUser = Depends(get_current_user)): ...

@router.get("/queue")
async def queue(user: CurrentUser = Depends(get_current_doctor)): ...
```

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
