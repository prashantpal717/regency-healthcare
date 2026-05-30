# Backend — Claude Code Context

Loaded automatically when working in `backend/**`. Inherits the
[root `CLAUDE.md`](../CLAUDE.md).

Deep reference: [`backend/ARCHITECTURE.md`](./ARCHITECTURE.md).

---

## Stack (don't reach outside this list without asking)

- Python 3.12
- FastAPI ≥ 0.111
- SQLAlchemy 2.0 async + Alembic
- Pydantic 2 (`pydantic[email]`, `pydantic-settings`)
- structlog ≥ 24
- APScheduler ≥ 3.10 (background jitter)
- Redis 7 (optional — degrades to in-memory `_MemoryRedis`)
- Meilisearch v1.7 (doctor/patient search)
- Anthropic SDK (doctor portal AI)
- OpenAI + LangChain + LangGraph + rank-bm25 + langdetect (Aria + health insights)

---

## Layout (top-level reminder)

```
backend/app/
├── main.py                 App factory, lifespan, middleware/routers mounted here
├── config.py               Pydantic settings (single source of env truth)
├── database.py             Async engine, Base, TimestampMixin, get_db()
├── dependencies.py         CurrentUser, role gates, get_active_patient_id
├── redis_client.py         Real Redis or _MemoryRedis fallback
├── ai/                     LLM client factory (Anthropic + Demo) + health_insights/
├── aria/                   Aria chatbot — LangGraph + BM25 RAG + TTS
├── middleware/             RequestID + Audit + Consent (order matters)
├── models/                 SQLAlchemy ORM (one model = one table)
├── schemas/                Pydantic request/response (one file per domain)
├── services/               Business logic — vendor-agnostic, no HTTP framework imports
├── routers/                Thin transport — call services, map domain errors → HTTP
└── tasks/                  APScheduler jobs (metrics_jitter for now)
```

Scoped rules live in:
- `app/routers/CLAUDE.md`
- `app/services/CLAUDE.md`
- `app/models/CLAUDE.md`

---

## Hard rules (backend-specific)

1. **Routers stay thin.** No business logic in routers. They call a service
   and map errors. See `app/routers/CLAUDE.md`.
2. **Services are vendor-agnostic.** No FastAPI imports, no `Request`,
   no `Response`. Pure async functions over typed DTOs. See `app/services/CLAUDE.md`.
3. **Migrations are mandatory** for every model change. Use
   `alembic revision --autogenerate -m "<verb_noun>"` then hand-edit
   the generated file to remove autogenerate noise. Migration numbers
   are zero-padded 4-digit prefixes (current head: **0011**).
   Boolean defaults must use `sa.text("true")` / `sa.text("false")` (not `"1"`/`"0"` — Postgres rejects the integer form). Revision IDs are capped at 32 chars (`version_num VARCHAR(32)`).
4. **Portable types only.** Never `from sqlalchemy.dialects.postgresql import ...`.
   Use `sa.Uuid(as_uuid=True, native_uuid=True)`, `sa.JSON`, `sa.String`, `sa.Float`.
5. **AI is pluggable.** Always go through `app.ai.get_llm_client()` so
   demo mode keeps working. Never import `anthropic.Client` directly
   in a service.
6. **Patient-data endpoints get the active patient via DI**, not from
   the JWT directly. Use `Depends(get_active_patient_id)` for `/me/*`
   style endpoints so caregiver "acting-for" context flows through. See
   `Architecture.md §19.11`.
7. **Audit before mutate.** Patient mutations (`/api/patients/*`) get
   auto-audited by `AuditMiddleware`. Caregiver mutations call
   `caregiver_service.write_audit()` explicitly. Don't write a patient-
   data mutating endpoint without one of these.
8. **No PII in logs.** Use `_mask_phone()` style helpers. Phone numbers,
   names in free-text, emails — all masked before `log.info()`.

---

## Workflow

| Task | Command |
|---|---|
| Add a backend endpoint | `/add-endpoint <domain>` |
| Run tests              | `make test` (Docker) or `cd backend && pytest -v --cov=app` |
| Add a migration        | `cd backend && alembic revision --autogenerate -m "verb_noun"` |
| Apply migrations       | `make migrate` |
| Lint                   | `cd backend && ruff check . && mypy .` |
| Boot dev server        | `cd backend && uvicorn app.main:app --reload --port 8000` |

---

## Anti-patterns (don't do these)

- ❌ Reading `request.headers` inside a service — pass it down from the router.
- ❌ Importing `from app.routers...` inside a service (services don't know about HTTP).
- ❌ `scalar_one_or_none()` on `Patient.user_id` lookups — use the oldest-Patient-wins pattern in `auth_service`. The caregiver subsystem makes 1:1 user↔patient untrue. See `Architecture.md §19.2`.
- ❌ `print()` for diagnostics — use `structlog.get_logger().info(event=..., key=value)`.
- ❌ Catching `Exception:` without re-raising or logging. Bare except masks bugs.
- ❌ Direct OpenAI / Anthropic calls — go through `app.ai` for Anthropic, `app.aria` for OpenAI chat, `app.ai.health_insights` for the LangGraph pipeline.
- ❌ Synchronous DB calls — every service is `async def`; use `await db.execute(...)`.
- ❌ `AuditLog(metadata=…)` — the column's Python attribute is `metadata_` (trailing underscore — `metadata` collides with SQLAlchemy `Base`). DB column name is `metadata`. Use `metadata_=…`.
- ❌ `scalar_one_or_none()` on `DrugMaster` / `InventoryBatch` lookups by generic name or drug_id — multiple brands per generic + multiple hospitals/batches make uniqueness unsafe. Use `.scalars().first()` with an explicit `ORDER BY`.
- ❌ `get_current_user` on pharmacy endpoints that need to work on kiosks — use `get_optional_user` (returns `CurrentUser | None`) and degrade gracefully when the user is anonymous.

---

## When to update which doc

| You added… | Update |
|---|---|
| A new endpoint | `backend/ARCHITECTURE.md` endpoint table + `CODE_DOCUMENTATION_REPORT.md` §2.x |
| A new model / column | `backend/ARCHITECTURE.md` data-model section + migration list + `CODE_DOCUMENTATION_REPORT.md` §3 |
| A new service | `backend/ARCHITECTURE.md` services section |
| A new background job | `backend/ARCHITECTURE.md` §26 + `CODE_DOCUMENTATION_REPORT.md` |
| A new env var | `backend/app/config.py` docstring + `CODE_DOCUMENTATION_REPORT.md` §4.1 + `.env.example` |
| A breaking auth/PII rule | Root `CLAUDE.md` hard rules section |

Run `/doc-feature <feature>` to update all the right places at once.
