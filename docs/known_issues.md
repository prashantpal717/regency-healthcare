## 7. Known Issues, TODOs & Technical Debt

### 7.1 TODO / FIXME comments found in the codebase

| File | Line | Note |
|---|---|---|
| `backend/app/routers/caregivers.py` | ~42 | "TODO" — IP-address resolution will move behind a trusted-proxy helper (currently reads `X-Forwarded-For` directly). |
| `frontend/app/(portal)/portal/profile/page.tsx` | ~140 | "TODO" — withdrawing data-processing consent must route through a dedicated account-deletion flow (not yet built). |

### 7.2 Stubs / TODOs documented in `Architecture.md` §19.9 (caregiver out-of-scope)

| Area | Production work owed |
|---|---|
| Aadhaar OTP for minors | UIDAI integration with last-4 masking |
| ABDM / ABHA linking | Full ABDM gateway client + consent-artefact storage |
| Document upload (court order / birth cert) | S3 presigned-URL pipeline |
| Real DLT-registered SMS | MSG91 / Exotel + DLT template approval |
| Admin review panel | Pending-relationship approval UI |
| Minor-turns-18 cron | APScheduler job per spec §6.7 |
| Annual re-consent ping | APScheduler reminder job |
| `dependent_linked_devices` UI | Add / verify / remove screens |

### 7.3 Implementation gaps vs documentation

| Area | Gap |
|---|---|
| Nurse portal | UI complete, backend router (`/api/nurse/*`) **not implemented** — MSW mocks only |
| Patient `ai-summary` SSE endpoint | Legacy `GET /api/patients/{id}/ai-summary` still present; new code should use `POST /me/ai-insights/regenerate` |
| Grievance audit | Mutations log to `structlog` but not to `audit_logs` (path is not under `/api/patients/*`) |
| Aria `chat-stream` | Deprecated SSE endpoint still mounted for back-compat |
| Frontend Jest | Configured but zero suites — QA is `tsc --noEmit` + manual |

### 7.4 Known limitations
- Doctor listing pagination — backend supports it; UI omits paging controls on most surfaces.
- Meilisearch sync — re-run `seed.py` after bulk DB inserts; no streaming sync.
- Patient cache slot scoping (caregiver) — every page that hits `/api/patients/me/*` must include `acting ?? "self"` in its React Query key. Convention enforced by review; no lint rule.

### 7.5 Pre-existing TypeScript drift (not introduced by recent work)
- `frontend/app/(portal)/portal/page.tsx` — 6 implicit-`any` warnings on render helpers (lines 122, 156).
- `frontend/lib/i18n/hi.ts` — literal-type drift across every Hindi string (the type model insists the Hindi value equal the English literal). Tracked; not blocking.

### 7.6 Troubleshooting & Docker Hotfixes (May 26 2026)
- **Problem: Missing SQLite database file and "no such table" errors**
  - Standing up the backend container standalone (without `DATABASE_URL` set) causes the database layer to default to SQLite (`sqlite+aiosqlite:///./regency.db`). Since `*.db` is ignored in `.gitignore`, the database file went missing on fresh checkouts. Standalone docker containers running with default `Dockerfile` CMD did not run migrations on startup, causing backgrounds tasks to fail with: `sqlite3.OperationalError: no such table: operations_metrics`.
  - **Resolution**:
    1. Recreated and seeded `backend/regency.db` on the host by executing migrations and seed scripts inside the container against the SQLite target.
    2. Updated `backend/Dockerfile` CMD to execute `alembic upgrade head` before starting the `uvicorn` development server. Standalone runs will now auto-migrate SQLite, preventing missing table errors.
- **Problem: Frontend Next.js proxy connection refused in Docker**
  - Next.js development server loaded `frontend/.env.local` inside the container via volume mounts. This file defined `API_URL=http://localhost:8000`, causing client/server-side API calls inside the container to connect to loopback `127.0.0.1:8000` (refused), instead of routing to the `backend` container (`http://backend:8000`).
  - **Resolution**:
    1. Added `API_URL: http://backend:8000` to the `environment` section of the `frontend` service in `docker-compose.yml`. Docker system variables take precedence over `.env.local` inside Next.js/dotenv, ensuring correct routing.
- **Problem: Shivani Khanna Seeding Script Crash**
  - Running `backend/scripts/seed_shivani_demo.py` crashed if the patient record for mobile `6387675925` did not exist (since it assumed it was pre-registered) or if there was no GP doctor (general-medicine) in Kanpur city (since the database only has GP doctors in Gorakhpur and Lucknow).
  - **Resolution**:
    1. Modified `seed_shivani_demo.py` to check for Shivani's phone number and automatically register her User and Patient profiles if they do not exist.
    2. Removed the city constraint (`AND h.city='Kanpur'`) for the general-medicine doctor search so the script successfully matches reference GPs in Gorakhpur or Lucknow.

---

