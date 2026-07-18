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

Runs **everything** off Docker — website, backend/API, the Aria-on-WhatsApp
bot, and the Aria-Voice telephony sidecar. Everything, including both public
tunnels, is a Docker container — **nothing needs its own terminal window**.
Follow top to bottom the morning of the presentation.

> ⚠️ **Golden rule:** run the backend **only** via Docker. Do **not** start a
> manual `uvicorn` — it grabs host port 8000, and the website's server-side
> rendering (which calls the Docker `backend` container) then loses its backend
> and **the website's data disappears** mid-demo. Same rule for `voice`: don't
> run `voice-local` alongside the Docker stack.

### 0 · Prerequisites (once per machine)
```bash
open -a Docker                 # start Docker Desktop, wait for the whale icon to stop animating
cp -n .env.example .env        # then fill in the values below if not already set
```
Root **`.env`** needs:
- `OPENAI_API_KEY` — Aria chat/STT/TTS (website + WhatsApp)
- `WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`,
  `WHATSAPP_WEBHOOK_VERIFY_TOKEN=regencyhealthcare`, `WHATSAPP_API_VERSION=v21.0`
- `VOICE_INGEST_SECRET` — any string, **must be byte-for-byte identical** to the
  same key in `voice/.env` (mismatch = calls silently don't show in the
  Command Centre, no error thrown)
- `NGROK_AUTHTOKEN_WHATSAPP` + `NGROK_WHATSAPP_DOMAIN` (reserved domain,
  survives restarts — Meta's callback URL never needs re-editing)
- `NGROK_AUTHTOKEN_VOICE` + `NGROK_VOICE_DOMAIN` (separate ngrok **account**;
  free tier = 1 tunnel per account, hence two accounts)

**`voice/.env`** needs `SARVAM_API_KEY` (STT/TTS) and the same
`VOICE_INGEST_SECRET` as root `.env`.

### 1 · Start every service (one command)
```bash
docker compose --profile voice up -d
```
`--profile voice` is what additionally brings up the `voice` sidecar and its
`ngrok-voice` tunnel — without it you only get website + WhatsApp (no phone
bot). This single command starts: Postgres, Redis, Meilisearch, `backend`
(auto-runs `alembic upgrade head`, serves the website's API **and** the
WhatsApp webhook on `:8000`), `frontend` (`:3000`), `voice` (`:8001`), and the
two `ngrok-*` tunnel containers. `make voice` does the same but also
rebuilds images first (slower — use `docker compose --profile voice up -d`
when images are already built and you just need things running again).

### 2 · Seed demo data (first run only, or after `make clean`)
```bash
make seed
```

### 3 · Verify every piece is actually healthy
Don't trust "container is Up" — a container can be Up and still broken
(stale env, dead upstream, expired API credits). Run all of these:

```bash
# Containers — everything should say "Up" (backend/postgres/redis also "healthy")
docker compose --profile voice ps -a

# Postgres / Redis
docker exec regency-healthcare-postgres-1 pg_isready -U regency          # → accepting connections
docker exec regency-healthcare-redis-1 redis-cli ping                    # → PONG

# Website
curl -s -o /dev/null -w "frontend %{http_code}\n" http://localhost:3000  # → 200

# Backend + WhatsApp webhook (local)
curl -s -o /dev/null -w "backend %{http_code}\n" http://localhost:8000/api/docs   # → 200
curl -s "http://localhost:8000/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=regencyhealthcare&hub.challenge=ok"  # → ok

# WhatsApp webhook through the PUBLIC tunnel (what Meta actually hits)
curl -s "https://<NGROK_WHATSAPP_DOMAIN>/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=regencyhealthcare&hub.challenge=ok"  # → ok

# Voice WebSocket through the PUBLIC tunnel (what Exotel actually hits)
# --http1.1 matters: ngrok defaults to HTTP/2, which shows a misleading 404 on a WS upgrade
curl -s --http1.1 -o /dev/null -w "voice ws %{http_code}\n" \
  -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" \
  -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
  https://<NGROK_VOICE_DOMAIN>/ws/exotel                                 # → 101

# Sarvam (STT/TTS) has live credits — a healthy voice container can still be SILENT if credits ran out
curl -s -o /dev/null -w "sarvam %{http_code}\n" -X POST https://api.sarvam.ai/text-to-speech \
  -H "api-subscription-key: $(grep '^SARVAM_API_KEY=' voice/.env | cut -d= -f2-)" \
  -H "Content-Type: application/json" -d '{"inputs":["test"],"target_language_code":"en-IN"}'  # → 200 (402 = out of credits)
```
Replace `<NGROK_WHATSAPP_DOMAIN>` / `<NGROK_VOICE_DOMAIN>` with the values
from root `.env`. Any command above returning something other than the
noted expected result means that piece is broken — see Troubleshooting.

### 4 · Point the external services at the tunnels
- **WhatsApp:** Meta → WhatsApp → API Setup → Callback URL should already be
  `https://<NGROK_WHATSAPP_DOMAIN>/api/whatsapp/webhook` (reserved domain, set
  once, never needs re-editing). Message the **business number** from a
  number added as a **verified test recipient**. Try: `hi` (branded
  greeting), `book appointment` (button flow — OPD token / tele slot), or
  Hinglish like `cardiologist kanpur me chahiye`.
- **Voice (Exotel):** App Bazaar → Voicebot applet → Applet URL should be
  `wss://<NGROK_VOICE_DOMAIN>/ws/exotel` (note: **`wss://`**, not `https://`
  — it's a WebSocket, not an HTTP callback).

### Service URLs
| What | URL |
|------|-----|
| Website (public + portals) | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/api/docs |
| WhatsApp bot | message the Meta business number from your phone |
| Voice bot | call the Exotel number wired to the Voicebot applet |
| ngrok request inspector | **not exposed to the host** — `docker logs -f regency-healthcare-ngrok-whatsapp-1` / `...-ngrok-voice-1` shows every tunnel connection instead |

### Troubleshooting (fast fixes mid-demo)
| Symptom | Fix |
|---------|-----|
| Everything unreachable, `docker ps` shows containers **Exited** | Docker Desktop restarted or the laptop slept and stopped containers — `open -a Docker`, wait for it to be ready, re-run **step 1** |
| WhatsApp webhook returns **503** / bot silent, calls don't show in Command Centre | Backend/voice has stale env (edited `.env` but didn't recreate) — `docker compose up -d --force-recreate backend` (and `voice` if `VOICE_INGEST_SECRET` changed) |
| Website shows **no data** | Backend container down, or a manual `uvicorn` grabbed host `:8000` — check with `lsof -nP -iTCP:8000 -sTCP:LISTEN` (should show `com.docker`, not `Python`); kill the manual process, `docker compose up -d backend` |
| Voice bot answers but is **silent** (no speech either way), containers all healthy | Sarvam out of credits — run the Sarvam curl check in step 3; **402** confirms it. Top up at dashboard.sarvam.ai, or drop a fresh key into `voice/.env` then `docker compose --profile voice up -d --force-recreate voice` (container env is frozen at creation — editing the file alone does nothing) |
| Edited `.env` or `voice/.env` and nothing changed | `docker compose up -d --force-recreate <service>` — a plain `restart` does **not** re-read `env_file` |
| `voice` container crash-loops after a fresh pull/rebuild | Image stale vs `voice/requirements.txt` — `docker compose --profile voice up -d --build voice` |
| ngrok logs show `heartbeat timeout` / `session closed, starting reconnect loop` | Usually self-heals within seconds (auto-reconnect). If the public URL stays unreachable for >1 min, `docker compose up -d --force-recreate ngrok-whatsapp` (or `ngrok-voice`) |
| ngrok tunnel URL changed unexpectedly | You're not using the reserved `--domain=` (check `NGROK_WHATSAPP_DOMAIN` / `NGROK_VOICE_DOMAIN` in `.env` are set) — reserved domains are stable across restarts, so this shouldn't normally happen |
| WhatsApp messages get **no reply** but a signed POST straight to the backend works | Meta's callback is pointed at the wrong tunnel (e.g. the voice domain) — check `docker logs regency-healthcare-ngrok-whatsapp-1` for the actual forwarding target; re-point Meta's Callback URL at `NGROK_WHATSAPP_DOMAIN` |
| A stray, unrelated `postgres` (or other) container shows up in `docker ps -a` alongside the `regency-healthcare-*` ones | Not part of this stack — check `docker inspect <id>` for port bindings before touching it; if it has none, it's harmless and can be ignored or `docker rm` if you're sure it's not needed |
| `docker compose ... ps` shows a service **Exited** with a non-zero code | `docker logs <container name> --tail 50` for the real error, then `docker compose up -d --force-recreate <service>` after fixing |

### Stop
```bash
docker compose --profile voice stop      # stop but KEEP data (fastest restart next time)
make clean                               # destroy containers + volumes (full reset — re-seed after)
```

## Services

| Service       | URL                             |
|---------------|----------------------------------|
| Frontend      | http://localhost:3000           |
| Backend API   | http://localhost:8000           |
| API Docs      | http://localhost:8000/api/docs  |
| Meilisearch   | http://localhost:7700           |
| Aria-Voice sidecar | http://localhost:8001 (opt-in — `--profile voice`, see demo runbook above) |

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
