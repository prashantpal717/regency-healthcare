# Backend Standards — FastAPI Service

Detailed conventions for `backend/app/`. Deep system map:
[`backend/ARCHITECTURE.md`](../../../../backend/ARCHITECTURE.md). Quick
anti-patterns: the scoped `backend/app/{routers,services,models}/CLAUDE.md`.

---

## 1. Layering — routers / services / models

The codebase is a strict three-layer cake. Keep the boundaries clean.

```
routers/   transport only — validate input, call a service, map errors → HTTP
services/  business logic — vendor-agnostic, raises domain exceptions
models/    SQLAlchemy ORM — portable types, no business logic
schemas/   Pydantic wire DTOs — request/response shapes
```

### Routers (`app/routers/`)
- **No business logic.** A router validates the Pydantic body, resolves
  auth dependencies, calls one service function, and returns the result.
- **Error mapping** is the router's job, not the service's:
  | Service raises | Router returns |
  |---|---|
  | `ValueError` | `400` |
  | `PermissionError` | `403` |
  | `LookupError` | `404` |
  | domain conflict (overlap/cap) | `409` |
- **Auth dependencies** (from `app/dependencies.py`):
  `get_current_user` · `get_current_patient` · `get_active_patient_id`
  (caregiver-aware) · `get_current_doctor` · `get_current_admin` ·
  `get_optional_user` (returns `CurrentUser | None`, used by pharmacy/lab
  kiosk endpoints).
- **Patient endpoints under `/api/patients/me/*` resolve identity via
  `Depends(get_active_patient_id)`** — never read `user.patient_id` from
  the JWT directly, or caregiver "acting-for" breaks.
- Mask PII in responses and logs. Reference patients by UUID.

### Services (`app/services/`)
- **Vendor-agnostic.** Never import `HTTPException`, `Request`, `Response`,
  or any FastAPI symbol in a service. Raise standard Python exceptions and
  let the router translate.
- **Transaction bounds:** a service method owns its unit of work. Use
  `SELECT … FOR UPDATE` for atomic counters (token issuance, queue
  capacity — see `opd_booking_service`, `pharmacy_service`).
- **AI calls are pluggable:** route Anthropic through
  `app.ai.get_llm_client()` and OpenAI/LangGraph through the graph
  builders (`build_aria_graph`, `build_insights_graph`, lab interpretation
  graph). Every AI path must have a deterministic `DemoClient`/stub
  fallback so the app runs offline with no API key.
- **Audit:** patient-data mutations are covered by `AuditMiddleware` for
  free under `/api/patients/*`. For other paths write an explicit
  `audit_log()` / `_audit()` row. Caregiver mutations use
  `caregiver_service.write_audit()` (separate `caregiver_audit_log` table).

### Models (`app/models/`)
- **Portable types only:** `sa.Uuid(as_uuid=True, native_uuid=True)`,
  `sa.JSON`, `sa.String`, `sa.Float`, `sa.Integer`. No Postgres dialect
  imports — they break the SQLite test DB.
- `Patient.user_id` is **nullable** (a caregiver's dependents may share a
  phone and have no own login).
- The `AuditLog` Python attribute is **`metadata_`** (trailing underscore)
  mapping to DB column `metadata` — `metadata` is reserved on the
  SQLAlchemy `Base`. Always pass `metadata_=…`.
- Money is stored as **integer paise** end-to-end (Billing E1). Never
  `Float` for currency.
- Foreign keys that are queried get an index.

---

## 2. Migrations (Alembic)

- One migration per feature/fix; sequential 4-digit prefixes
  (head is `0027` as of the Lab programme).
- `render_as_batch=True` is set in `alembic/env.py` — required for
  `ALTER TABLE` on SQLite.
- **Boolean defaults:** `sa.text("true")` / `sa.text("false")` — never
  `"1"`/`"0"` (silently accepted by SQLite, rejected by Postgres).
- **Timestamps:** `created_at`/`updated_at` need
  `server_default=sa.func.now()` (the `TimestampMixin` expects a DB-side
  default; omitting it makes ORM inserts violate NOT NULL).
- **Revision IDs ≤ 32 chars** (`alembic_version.version_num` is
  `VARCHAR(32)`). Rename the file rather than abbreviate the prefix.
- Backfills go in the same migration's `upgrade()` as raw SQL.
- Round-trip every migration: `alembic upgrade head` then
  `alembic downgrade -1 && alembic upgrade head`.

---

## 3. Schemas (Pydantic 2)

- Request and response models live in `app/schemas/<domain>.py`.
- Canonical bilingual shape from the DB is `name_en` / `name_hi`; the
  frontend transformer collapses it to `name` — keep that contract.
- Pin consent policy version via `DPDP_POLICY_VERSION` in
  `app/schemas/patient.py` (currently `"2026-05-v1"`).

---

## 4. AI subsystems

- Doctor-portal clinical AI (`app/ai/`): SSE over POST; event types
  `token` · `soap` · `discharge` · `interaction` · `done` · `error`.
- Aria (`app/aria/`): LangGraph nodes detect-language → classify-intent →
  (emergency | scope-guard | consent → retrieve → generate), BM25 RAG over
  `backend/knowledge_base/regency_knowledge.md`.
- Health insights + lab interpretation: LangGraph pipelines with module-
  level graph caches and deterministic scoring nodes.
- **Every AI output that mutates state is gated by an explicit
  accept/reject step — no auto-save.**

---

## 5. Background jobs (`app/tasks/`)

Expose `start(scheduler)` / `stop(scheduler)` (or a `register_*` helper)
and wire both calls inside the `lifespan` context in `main.py`, after
`start_scheduler()`. The scheduler starts only after the DB ping.

---

## 6. Testing

- `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`). Coverage gate
  `fail_under = 70` (`pyproject.toml`).
- Every new endpoint ships at least one happy-path + one error-path test.
- `conftest.py` provides an async client, `FakeRedis`, and an isolated DB
  per test.
- Lint clean before done: `ruff check . && mypy .`.

---

## 7. Documentation routing (when explicitly requested)

| You added… | Document in |
|---|---|
| Endpoint | `backend/ARCHITECTURE.md §4` router table + `docs/api_reference.md` |
| Service | `backend/ARCHITECTURE.md §5` services table |
| Model / column / migration | `backend/ARCHITECTURE.md §6` + `docs/database_schema.md` |
| Background job | `backend/ARCHITECTURE.md §8` + `docs/features_delivered.md` |
| Env var | `app/config.py` docstring + `.env.example` + `docs/config_and_env.md` |
| Auth/PII rule | root `CLAUDE.md` hard rules + `docs/compliance.md` |
| New domain | a `docs/domains/<domain>.md` index entry |
