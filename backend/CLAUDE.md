# Backend — Claude Code Context

Refer to the `document-fullstack-codebase` skill for comprehensive backend coding, documentation, and database standards.

Deep reference: [`backend/ARCHITECTURE.md`](./ARCHITECTURE.md).

---

## Workflow Commands

| Task | Command |
|---|---|
| Run tests              | `cd backend && pytest -v --cov=app` |
| Add a backend endpoint | `/add-endpoint <domain>` |
| Add a migration        | `cd backend && alembic revision --autogenerate -m "verb_noun"` |
| Apply migrations       | `cd backend && alembic upgrade head` |
| Lint                   | `cd backend && ruff check . && mypy .` |
| Boot dev server        | `cd backend && uvicorn app.main:app --reload --port 8000` |

---

## Documentation updates (Only when explicitly requested by user)

| You added… | Document in (only when requested) |
|---|---|
| A new endpoint | `backend/ARCHITECTURE.md` endpoint table + `docs/api_reference.md` |
| A new model / column | `backend/ARCHITECTURE.md` + `docs/database_schema.md` |
| A new service | `backend/ARCHITECTURE.md` services section |
| A new background job | `backend/ARCHITECTURE.md` §8 + `docs/features_delivered.md` |
| A new env var | `backend/app/config.py` docstring + `docs/config_and_env.md` + `.env.example` |
| A breaking auth/PII rule | Root `CLAUDE.md` hard rules + `docs/compliance.md` |

Run `/doc-feature <feature>` to update all the right places at once.
