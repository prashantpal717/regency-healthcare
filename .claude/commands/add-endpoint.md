---
description: Scaffold a new backend endpoint — router + service + schema + tests + migration if needed
argument-hint: <domain> [endpoint-name]
---

# /add-endpoint

Scaffold a new backend endpoint following the conventions in
`backend/CLAUDE.md`, `backend/app/routers/CLAUDE.md`,
`backend/app/services/CLAUDE.md`, and `backend/app/models/CLAUDE.md`.

## Arguments
- `$1` (domain) — existing or new domain (e.g. `inventory`, `nurse`, `lab`)
- `$2` (optional endpoint name) — verb_noun (e.g. `record_vitals`, `list_wards`)

## Workflow

1. **Confirm scope with the user** before writing any code:
   - Does `backend/app/routers/<domain>.py` already exist? If not, will be created.
   - What HTTP method + path?
   - Request shape? Response shape?
   - Auth: `get_current_user` / `get_current_patient` / `get_active_patient_id` / `get_current_doctor` / `get_current_admin`?
   - Does it need a new model column / table? (→ migration needed)
   - Does it need a new Pydantic schema?

2. **Scaffold files in this order:**
   a. `backend/app/schemas/<domain>.py` — request + response Pydantic models
   b. `backend/app/models/<domain>.py` — ONLY if new tables/columns; remember portable types only
   c. `backend/alembic/versions/<NNNN>_<verb_noun>.py` — ONLY if model changed; use `alembic revision --autogenerate -m "verb_noun"` then clean up
   d. `backend/app/services/<domain>_service.py` — business logic, vendor-agnostic
   e. `backend/app/routers/<domain>.py` — thin router calling the service
   f. `backend/tests/test_<domain>.py` — at least one happy-path + one error-path test
   g. Mount the router in `backend/app/main.py` if it's a new router file

3. **Verify:**
   - `cd backend && ruff check . && mypy .` (lint clean)
   - `pytest tests/test_<domain>.py -v` (new tests pass)
   - If migration: `alembic upgrade head` succeeds; `alembic downgrade -1 && alembic upgrade head` round-trips

4. **Document (when requested):**
   - Add the endpoint to `backend/ARCHITECTURE.md` §4 router table
   - Add to `docs/api_reference.md` in the relevant subsection
   - If a new feature: add to `docs/features_delivered.md`

## Rules to honour

- Routers stay thin (see `backend/app/routers/CLAUDE.md`).
- Services don't import FastAPI (see `backend/app/services/CLAUDE.md`).
- Models use portable SQLAlchemy types only (see `backend/app/models/CLAUDE.md`).
- Patient endpoints default to `get_active_patient_id` for caregiver support.
- Mutating patient endpoints get `AuditMiddleware` for free under `/api/patients/*` — for non-patient paths, write an explicit audit call.

## Output

When done, summarise:
- Files created / modified
- Migration number (if any)
- Endpoint URL + method + auth
- Test result
- Doc updates made
