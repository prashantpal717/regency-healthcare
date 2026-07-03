# Regency Healthcare — AI-Powered Patient Experience Platform

A fully functional, locally runnable MVP of Regency Healthcare's AI platform covering:

- **Public website** — home, specialties, hospitals, doctor discovery, in-page Aria chatbot. "Book Appointment" CTAs route into Aria → DPDP consent → in-chat booking.
- **Patient portal** — dashboard, appointments, vitals, medications, prescriptions, lab reports, billing, notifications, profile, AI health-score regeneration, pharmacy-order tracking (5-step status + token + invoice).
- **Caregiver subsystem** — one account can manage multiple dependents (minors, elders, spouses, wards) with DPDP-Act-2023-compliant OTP consent, 9-flag granular permissions, audit log, and a profile-switcher in the header.
- **Aria AI chatbot** — LangGraph + OpenAI GPT-4o-mini with BM25 RAG, always-on voice dictation (TTS) with header mute toggle, Whisper STT, DPDP consent gating, in-chat doctor-appointment booking. Project-grounded knowledge base (34 chunks covering real platform features).
- **Doctor's portal** — OPD queue, clinical canvas, SOAP authoring (manual / voice / AI), e-prescriptions with drug-interaction checks, IPD with AI discharge summaries, weekly schedule.
- **Hospital operations dashboard** — real-time bed/OPD/ICU/surgery metrics.
- **Pharmacy portal (MVP B1–B4)** — 3-lane priority queue (P1 Emergency ≤ 5 min · P2 IPD ≤ 20 min · P3 OPD ≤ 45 min) with deterministic scoring, 6-check validation pipeline, guided dispensing (scan → verify → complete), FEFO inventory accounting, emergency fast-track with WebAudio alert, smart inventory dashboard + one-click purchase requests, drug substitution suggester (generic/therapeutic/brand), auto-invoice with GST, auto-token allocation, public TV counter-display, paginated audit-log viewer.
- **Nurse portal** — ward overview, task list, vitals log.
- **Front Desk portal** — reception dashboard, patient register/search, OPD/Teleconsult booking + walk-in override, check-in, consultation-fee collection with printable invoice.
- **Billing & Payments portal** — the financial backbone (money stored as integer paise). Tariff/rate-plan/payer/package config; a billing desk with accounts, counter collection, discounts (role-limited) + refunds, day-close; **IPD running bills** with advances + packages + discharge settlement; and **insurance/TPA cashless claims** (eligibility → preauth → approval → settlement). Consolidates front-desk + pharmacy charge-capture onto one accrual ledger.
- **Admin** — grievance queue, consent management, staff hub.

For the full architectural picture, read [`ARCHITECTURE.md`](./ARCHITECTURE.md).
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

## 🎤 Live demo runbook (MVP presentation)

Runs **everything** — the website **and** the Aria-on-WhatsApp bot — off a
single Docker backend. Follow top to bottom.

> ⚠️ **Golden rule:** run the backend **only** via Docker. Do **not** start a
> manual `uvicorn` — it grabs host port 8000, and the website's server-side
> rendering (which calls the Docker `backend` container) then loses its backend
> and **the website's data disappears** mid-demo.

### 0 · Prerequisites (once)
```bash
open -a Docker                 # start Docker Desktop, wait until it's running
cp .env.example .env           # then fill in OPENAI_API_KEY + WHATSAPP_* (see below)
```
The WhatsApp bot needs these in the project-root `.env`:
`WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`,
`WHATSAPP_WEBHOOK_VERIFY_TOKEN=regencyhealthcare`, `WHATSAPP_API_VERSION=v21.0`.

### 1 · Start all services (one command)
```bash
docker compose up -d postgres redis meilisearch backend frontend
```
This brings up Postgres, Redis, Meilisearch, the backend (auto-runs
`alembic upgrade head`, serves the API **and** the WhatsApp webhook on `:8000`),
and the website on `:3000`.

### 2 · Seed demo data (first run only)
```bash
make seed
```

### 3 · Verify the stack is healthy
```bash
docker exec regency-healthcare-redis-1 redis-cli ping                     # → PONG
curl -s -o /dev/null -w "backend %{http_code}\n" http://localhost:8000/api/docs   # → 200
open http://localhost:3000                                                # website has data
```

### 4 · Expose the WhatsApp webhook (public URL for Meta)
```bash
ngrok http --domain=scary-pacify-patience.ngrok-free.dev 8000
```
Confirm Meta can reach it (should print `ok`):
```bash
curl "https://scary-pacify-patience.ngrok-free.dev/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=regencyhealthcare&hub.challenge=ok"
```
Then message the WhatsApp **business number** (from Meta → WhatsApp → API Setup)
from a number added as a **verified test recipient**. Try: `hi` (branded
greeting), `book appointment` (button flow — OPD token / tele slot), or a
Hinglish message like `cardiologist kanpur me chahiye`.

### Service URLs
| What | URL |
|------|-----|
| Website (public + portals) | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/api/docs |
| ngrok inspector (live WhatsApp requests) | http://localhost:4040 |
| WhatsApp bot | message the Meta business number from your phone |

### Troubleshooting (fast fixes mid-demo)
| Symptom | Fix |
|---------|-----|
| WhatsApp webhook returns **503** / bot silent | Backend has stale env — `docker compose up -d --force-recreate backend` |
| Website shows **no data** | Backend container down — `docker compose up -d backend`; never run manual `uvicorn` |
| Everything unreachable after laptop sleep | Docker stopped — `open -a Docker`, wait, re-run **step 1** |
| Edited `.env` and nothing changed | `docker compose up -d --force-recreate backend` (a plain `restart` won't re-read `env_file`) |
| ngrok URL changed | Re-point Meta's Callback URL, or always use the reserved `--domain=` above |

### Stop
```bash
docker compose stop      # stop but KEEP data (fastest restart next time)
make clean               # destroy containers + volumes (full reset)
```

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
| Senior pharmacist    | Email login — `senior.pharmacist@regencyhealth.co.in`, password `SrPharm@4321` (seeded by `seed_pharmacy.py`; senior-approval UI shipping in a follow-up). |
| Inventory manager    | Email login — `inventory@regencyhealth.co.in`, password `Inventory@4321`. |
| Nurse                | Staff login — username `nurse`, password `nurse123`. |
| Finance (billing config) | Email login — `finance@regencyhealth.co.in`, password `Finance@4321`. Owns the **Billing Configuration** screen (`/billing`) — tariff master, rate plans, payers, packages. |
| Billing executive    | Email login — `billing@regencyhealth.co.in`, password `Billing@4321`. Billing desk: accounts, IPD bills, claims (`/billing/*`). |
| Cashier              | Email login — `cashier@regencyhealth.co.in`, password `Cashier@4321`. Counter collection + day-close. |
| Front Desk (Reception) | Email login — `reception@regencyhealth.co.in`, password `Reception@4321`. Reception dashboard, register/search, OPD/Teleconsult booking + walk-in, check-in, consult-fee collection (`/frontdesk/*`). |
| Lab & Pathology      | Staff login — username `admin`, password `admin123` (lab portal is gated on the `admin` role; dedicated lab_tech / phlebotomist / pathologist roles are a later auth slice). Worklist + QC + validation at `/lab/*`. |
| Lab status board (TV) | Open `http://localhost:3000/lab-display` — **no auth**, public lab status board. |
| Counter display (TV) | Open `http://localhost:3000/pharmacy/counter-display` — **no auth**, polls every 3 s, designed for an unattended waiting-area TV. |

Aria works in deterministic-stub mode without any API key. Set
`OPENAI_API_KEY` in the project-root `.env` for live chat + STT
(Whisper) + TTS. After editing `.env`, run
`docker compose up -d --force-recreate backend` — a plain `restart`
won't re-read `env_file`.

## Make commands

| Command        | Description                                                |
|----------------|------------------------------------------------------------|
| `make dev`     | Start the full stack with hot reload (Docker)              |
| `make seed`    | Seed the database with demo doctors, patients, slots, etc. |
| `make migrate` | Run Alembic migrations (currently up to **0027**)          |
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
  - Aria chatbot — LangGraph + OpenAI `gpt-5-nano` with BM25 RAG over `backend/knowledge_base/regency_knowledge.md`.
- **Auth** — JWT (HS256). Patient flow: mobile + password → OTP. Staff flow: username + password. Caregiver "acting-for" context is carried per-request as an `X-Acting-For: <patient_uuid>` header and validated server-side against an active relationship.
- **i18n** — Hindi + English. Toggle persists in `localStorage`. Every user-facing string is mirrored in both `lib/i18n/en.ts` and `lib/i18n/hi.ts`.
- **Compliance** — DPDP Act 2023 + IT Act 2000. Address + 3 consent flags captured at registration (with policy version + timestamp); caregiver relationships require explicit OTP consent from the dependent's phone; every mutation goes through `AuditMiddleware` or an explicit `audit_log()` call.

## Cities & facilities

Regency Healthcare operates across **Kanpur**, **Lucknow**, and
**Gorakhpur** with 240+ specialist doctors across 7 facilities since
1995.

**Emergency**: 9228052805
