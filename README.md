# Regency Healthcare — AI-Powered Patient Experience Platform

A fully functional, locally runnable MVP of Regency Healthcare's AI platform covering:

- **Public website** — home, specialties, hospitals, doctor discovery, in-page Aria chatbot.
- **Patient portal** — dashboard, appointments, vitals, medications, prescriptions, lab reports, billing, notifications, profile, AI health-score regeneration.
- **Caregiver subsystem** — one account can manage multiple dependents (minors, elders, spouses, wards) with DPDP-Act-2023-compliant OTP consent, 9-flag granular permissions, audit log, and a profile-switcher in the header.
- **Aria AI chatbot** — LangGraph + OpenAI GPT-4o-mini with BM25 RAG, voice (STT/TTS), DPDP consent gating, and an in-chat doctor-appointment booking flow.
- **Doctor's portal** — OPD queue, clinical canvas, SOAP authoring (manual / voice / AI), e-prescriptions with drug-interaction checks, IPD with AI discharge summaries, weekly schedule.
- **Hospital operations dashboard** — real-time bed/OPD/ICU/surgery metrics.
- **Pharmacy portal** — prescription fulfilment pipeline (pending → dispensing → ready → collected).
- **Nurse portal** — ward overview, task list, vitals log.
- **Admin** — grievance queue, consent management, staff hub.

For the full architectural picture, read [`Architecture.md`](./Architecture.md).
For the latest documentation-pass log, read [`CODE_DOCUMENTATION_REPORT.md`](./CODE_DOCUMENTATION_REPORT.md).

## Quick start

```bash
# Docker (recommended) — Postgres + Redis + Meilisearch + backend + frontend
cp .env.example .env
docker compose up --build

# In a new terminal, seed the demo data
make seed

# Open the app
open http://localhost:3000
```

For local-only development without Docker, the backend defaults to a
SQLite file (`backend/regency.db`) and an in-memory Redis stub — handy
for quick iteration on a laptop without a container runtime.

## Services

| Service       | URL                            |
|---------------|--------------------------------|
| Frontend      | http://localhost:3000          |
| Backend API   | http://localhost:8000          |
| API Docs      | http://localhost:8000/api/docs |
| Meilisearch   | http://localhost:7700          |

## Demo credentials

| Surface              | How to sign in                                                  |
|----------------------|-----------------------------------------------------------------|
| Patient portal       | Mobile + password → OTP. In `APP_ENV=development` the OTP is logged to the backend stdout and returned in the API response so QA can complete the flow without an SMS gateway. |
| Doctor portal        | Staff login (`/staff-login`) — username `drsharma`, password `doctor123`. |
| Admin / Operations   | Staff login — username `admin`, password `admin123`. |
| Pharmacy             | Staff login — username `pharma`, password `pharma123`. |
| Nurse                | Staff login — username `nurse`, password `nurse123`. |

Aria works in deterministic-stub mode without any API key. Set
`OPENAI_API_KEY` in `.env` for live chat + STT (Whisper) + TTS.

## Make commands

| Command        | Description                                                |
|----------------|------------------------------------------------------------|
| `make dev`     | Start the full stack with hot reload (Docker)              |
| `make seed`    | Seed the database with demo doctors, patients, slots, etc. |
| `make migrate` | Run Alembic migrations (currently up to **0010**)          |
| `make test`    | Run the backend test suite with coverage                   |
| `make lint`    | Lint backend (Ruff + mypy) and frontend                    |
| `make logs`    | Tail backend + frontend logs                               |
| `make shell`   | Open a shell inside the backend container                  |
| `make clean`   | Stop and destroy all containers + volumes                  |

## Architecture at a glance

- **Backend** — FastAPI (Python 3.12) + SQLAlchemy 2 async + Alembic + Pydantic 2. Postgres 16 in production, SQLite for local dev. Redis 7 (or in-memory fallback) for OTP and short-lived state. Meilisearch v1.7 for doctor search. APScheduler for background jitter on the operations metrics.
- **Frontend** — Next.js 14 (App Router) + TypeScript + Tailwind CSS + shadcn/ui primitives + Zustand for client state + TanStack React Query for server state + MSW for mockable handlers.
- **AI**
  - Doctor portal SOAP, drug interactions, discharge summaries — Anthropic Claude (`claude-sonnet-4-20250514`) with deterministic `DemoClient` fallback when `ANTHROPIC_API_KEY` is unset.
  - Patient health-score + summary — LangGraph pipeline (gather → score → summarise) backed by OpenAI.
  - Aria chatbot — LangGraph + OpenAI `gpt-4o-mini` with BM25 RAG over `backend/knowledge_base/regency_knowledge.md`.
- **Auth** — JWT (HS256). Patient flow: mobile + password → OTP. Staff flow: username + password. Caregiver "acting-for" context is carried per-request as an `X-Acting-For: <patient_uuid>` header and validated server-side against an active relationship.
- **i18n** — Hindi + English. Toggle persists in `localStorage`. Every user-facing string is mirrored in both `lib/i18n/en.ts` and `lib/i18n/hi.ts`.
- **Compliance** — DPDP Act 2023 + IT Act 2000. Address + 3 consent flags captured at registration (with policy version + timestamp); caregiver relationships require explicit OTP consent from the dependent's phone; every mutation goes through `AuditMiddleware` or an explicit `audit_log()` call.

## Cities & facilities

Regency Healthcare operates across **Kanpur**, **Lucknow**, and
**Gorakhpur** with 240+ specialist doctors across 7 facilities since
1995.

**Emergency**: 9228052805
