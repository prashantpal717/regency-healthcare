# Regency Healthcare — AI-Powered Patient Experience Platform

A fully functional, locally runnable MVP of Regency Healthcare's AI platform covering:
- Public website (home, specialties, hospitals, doctor discovery)
- Patient portal (dashboard, appointments, records, medications, reports)
- Aria AI health chatbot (symptom guidance, specialty routing, appointment booking)
- Hospital operations dashboard (real-time bed/OPD/ICU/surgery metrics)
- Doctor Co-Pilot (AI differentials, SOAP note drafting)
- Admin panel (grievance queue, consent management)

## Quick Start

```bash
# 1. Copy env and start services
cp .env.example .env
docker compose up --build

# 2. In a new terminal, seed the database
make seed

# 3. Open the app
open http://localhost:3000

# 4. Login with any mobile number — OTP is always 1234 (printed in backend logs)
```

## Services

| Service       | URL                          |
|---------------|------------------------------|
| Frontend      | http://localhost:3000        |
| Backend API   | http://localhost:8000        |
| API Docs      | http://localhost:8000/api/docs |
| Meilisearch   | http://localhost:7700        |

## Demo Credentials

- **Mobile**: Any 10-digit number
- **OTP**: `1234` (printed to backend console)
- **AI**: Works in demo mode without an API key. Set `ANTHROPIC_API_KEY` in `.env` for live Claude.

## Make Commands

| Command        | Description                              |
|----------------|------------------------------------------|
| `make dev`     | Start full stack with hot reload         |
| `make seed`    | Seed database with demo data             |
| `make migrate` | Run Alembic migrations                   |
| `make test`    | Run backend test suite with coverage     |
| `make lint`    | Lint backend (Ruff+mypy) + frontend      |
| `make logs`    | Tail backend + frontend logs             |
| `make shell`   | Open shell in backend container          |
| `make clean`   | Destroy all containers and volumes       |

## Architecture

- **Backend**: FastAPI (Python 3.12) + SQLAlchemy async + PostgreSQL 16
- **Frontend**: Next.js 14 (App Router) + TypeScript + Tailwind CSS + shadcn/ui
- **AI**: Anthropic Claude (`claude-sonnet-4-20250514`) with deterministic demo fallback
- **Search**: Meilisearch v1.7
- **Cache/OTP**: Redis 7
- **Auth**: JWT + mobile OTP (dev OTP: `1234`)
- **i18n**: Hindi + English (toggle persisted in localStorage)

## Cities & Facilities

Regency Healthcare operates across Kanpur, Lucknow, and Gorakhpur with 240+ specialist
doctors across 7 facilities since 1995.

**Emergency**: 9228052805
