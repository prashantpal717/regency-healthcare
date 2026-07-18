## 4. Configuration & Environment Variables

Loaded by `pydantic-settings` from `.env` (project root) or process
env. Source of truth: `backend/app/config.py`. Frontend reads
`NEXT_PUBLIC_*` at build time.

> **`.env` path resolution** — `pydantic-settings`' `env_file=".env"`
> resolves relative to CWD, which inside the backend container is
> `/app` (i.e. `backend/`). The real `.env` lives at the project
> root. Fixed by computing the path explicitly:
> ```python
> _PROJECT_ROOT_ENV = Path(__file__).resolve().parent.parent.parent / ".env"
> model_config = SettingsConfigDict(env_file=(str(_PROJECT_ROOT_ENV), ".env"), …)
> ```
> Symptom before the fix: `OPENAI_API_KEY` looked empty, Aria fell back
> to offline-stub mode, and `EMERGENCY_PHONE` defaulted to the wrong number.

### 4.1 Backend

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL`               | No  | `sqlite+aiosqlite:///./regency.db` | SQLAlchemy async URL. Set to `postgresql+asyncpg://…` in prod. |
| `REDIS_URL`                  | No  | `` (empty)                         | Empty → in-memory `_MemoryRedis` fallback. Single-worker dev only. |
| `MEILISEARCH_URL`            | No  | `http://localhost:7700`            | Meilisearch base URL |
| `MEILISEARCH_KEY`            | No  | `regency_meili_dev`                | Master key |
| `JWT_SECRET`                 | **Yes** in prod | `dev_secret_change_this_in_production_abcdef1234567890` | ≥ 32 chars; startup validator rejects shorter values |
| `JWT_ALGORITHM`              | No  | `HS256` | |
| `ACCESS_TOKEN_EXPIRE_MINUTES`| No  | `1440` (24 h) | Access JWT lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS`  | No  | `30` | Refresh JWT lifetime |
| `ANTHROPIC_API_KEY`          | No  | `` | Empty → `DemoClient` for doctor-portal AI flows |
| `OPENAI_API_KEY`             | No  | `` | Empty → Aria + health-insights fall back to deterministic stubs |
| `OPENAI_MODEL`               | No  | `gpt-5-nano` | Aria + health-insights model |
| `ARIA_MAX_TOKENS`            | No  | `200` | Per-turn cap |
| `ARIA_TEMPERATURE`           | No  | `0.3` | Low for factual replies |
| `ARIA_KNOWLEDGE_PATH`        | No  | `knowledge_base/regency_knowledge.md` | BM25 RAG source |
| `ETA_ROLLING_WINDOW`         | No  | `50` | OPD ETA engine averages this many most-recent **completed** consultations to predict a token's visit time (M19.9-P2). |
| `ETA_MIN_SAMPLES`            | No  | `5` | Minimum completions before the rolling average is trusted; below it, the cold-start default is used. |
| `ETA_DEFAULT_MINUTES`        | No  | `10.0` | Cold-start per-consultation minutes (on `doctor_analytics`) until enough samples exist. |
| `OPD_SESSION_WINDOW_DAYS`    | No  | `14` | How many days ahead OPD sessions are materialised + bookable (nightly sweep horizon). |
| `BOOKING_ACTIVE_CAP`         | No  | `3` | Max active upcoming appointments (OPD + Teleconsult) a patient may hold within `BOOKING_WINDOW_DAYS`; beyond it online booking is blocked (M19.9-FIX6). |
| `BOOKING_WINDOW_DAYS`        | No  | `7` | Look-ahead window for the active-cap rule. |
| `NOSHOW_BLOCK_THRESHOLD`     | No  | `3` | `≥` this many no-shows in `NOSHOW_WINDOW_DAYS` soft-blocks **online** booking (front-desk walk-ins still allowed). |
| `NOSHOW_WINDOW_DAYS`         | No  | `7` | No-show look-back window. |
| `BOOKING_VERIFY_TTL`         | No  | `300` | Seconds a phone stays OTP-verified to complete a guest booking. |
| `APP_ENV`                    | No  | `development` | Controls log format + dev OTP visibility + CORS |
| `LOG_LEVEL`                  | No  | `INFO` | `DEBUG` / `INFO` / `WARNING` … |
| `CORS_ORIGINS`               | No  | `http://localhost:3000` | Comma-separated |
| `EMERGENCY_PHONE`            | No  | `9228052805` (per `.env.example`); code default `0512-308111` | Surfaced to Aria + emergency banners |
| `VOICE_INGEST_SECRET`        | **Yes** to log calls | `` (empty) | Shared secret the Aria-Voice sidecar presents on `/api/voice/*` ingest (`X-Voice-Ingest-Secret`, hmac, **fails closed** → 503 when empty). Must match the sidecar's value. |
| `VOICE_CALLER_HASH_SALT`     | No  | `regency_voice_dev_salt_change_me` | Salt for the one-way SHA-256 of caller numbers (repeat-caller detection without storing the MSISDN — DPDP). |
| `VOICE_CONSENT_POLICY_VERSION`| No | `voice-v1-2026-06` | Policy version stamped on a call when the caller consents. |
| `VOICE_ANALYTICS_ENABLED`    | No  | `true` | Master switch for the post-call analytics sweeper. |
| `VOICE_ANALYTICS_MODEL`      | No  | `` (empty) | Empty → rule-based analysis only. Set a local **Ollama** tag (e.g. `qwen2.5:3b`) to upgrade — on-device only (DPDP), never OpenAI. |
| `OLLAMA_BASE_URL`            | No  | `http://localhost:11434` | Local Ollama server for post-call analysis. |
| `VOICE_ANALYTICS_TIMEOUT_SECONDS` | No | `20.0` | Hard cap on the local-model call (background work). |
| `VOICE_ANALYTICS_INTERVAL_SECONDS`| No | `20` | Pending-row sweeper cadence (seconds). |
| `FEEDBACK_GLOBAL_CAP_DAYS`   | No  | `7` | Feedback survey-fatigue governor: max one survey per **patient** per window across all trigger rules (IPD discharge instrument bypasses + supersedes). `0` disables. |
| `FEEDBACK_K_MIN`             | No  | `5` | k-anonymity floor for employee-feedback aggregates (pulse/eNPS/scorecards/XM matrix) — department rows below this response count are suppressed for every caller. |

### 4.2 Frontend (build-time)

| Variable | Default | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_URL`         | `http://localhost:8000` | Used by docker-compose only; local dev uses Next.js rewrites |
| `API_URL`                     | (none — set in `frontend/.env.local` for local dev) | Backend target for `/api/*` rewrites |
| `NEXT_PUBLIC_EMERGENCY_PHONE` | `9228052805` | Shown on emergency banners |
| `NEXT_PUBLIC_APP_ENV`         | `development` | Toggles dev affordances |
| `NEXT_PUBLIC_USE_MSW`         | `false` | `true` → frontend hits MSW mocks instead of the real backend |

---

