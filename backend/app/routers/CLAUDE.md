# Backend Routers — Claude Code Context

Loaded automatically when working in `backend/app/routers/**`.
Inherits [`backend/CLAUDE.md`](../../CLAUDE.md) and root rules.

---

## The one rule

**Routers are transport. They do three things, in this order:**

1. **Validate** — receive a Pydantic request schema (parsed by FastAPI).
2. **Delegate** — call a single service function with typed args.
3. **Translate** — map domain errors (`ValueError`, `PermissionError`,
   `LookupError`) to the right `HTTPException`.

If you're tempted to write business logic in a router, stop and write
it in a service first.

---

## Canonical router shape

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_patient, get_active_patient_id, CurrentUser
from app.schemas.foo import FooRequest, FooResponse
from app.services import foo_service

router = APIRouter(prefix="/api/foo", tags=["foo"])


@router.post("/bar", response_model=FooResponse, status_code=status.HTTP_201_CREATED)
async def create_bar(
    body: FooRequest,
    patient_id: UUID = Depends(get_active_patient_id),   # caregiver-aware
    db: AsyncSession = Depends(get_db),
) -> FooResponse:
    """One-line summary.

    Honours ``X-Acting-For`` for caregiver context.
    """
    try:
        result = await foo_service.create_bar(patient_id, body, db)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return FooResponse.model_validate(result)
```

---

## Dependency-injection cheat sheet

| Need | Use |
|---|---|
| Any signed-in user                              | `Depends(get_current_user)` |
| Must be a patient (with patient_id claim)       | `Depends(get_current_patient)` |
| Caregiver-aware patient context (THE DEFAULT for `/me/*`) | `Depends(get_active_patient_id)` |
| Must be a doctor                                | `Depends(get_current_doctor)` |
| Must be admin or doctor                         | `Depends(get_current_admin)` |
| DB session                                      | `Depends(get_db)` |

Use `get_active_patient_id` for any patient endpoint a caregiver might
hit on a dependent's behalf. Using `user.patient_id` directly is a bug
in caregiver mode.

---

## Path conventions

- Patient self-service: `/api/patients/me/*` (caregiver-aware).
- Public lookup: `/api/{resource}` or `/api/{resource}/{slug}`.
- Domain-scoped: `/api/{resource}/{id}/...`.
- Avoid `/api/v2/...` — versioning is a future concern; we're on v1.
- Use kebab-case in URLs (`/ai-insights`, `/lab-reports`), snake_case in code.

---

## Status code conventions

| Operation | Status |
|---|---|
| Successful GET | `200` |
| Created (POST that creates) | `201 Created` |
| Successful action with no return body (cancel, mark-read) | `204 No Content` |
| Validation / domain error from service | `400 Bad Request` |
| Missing or invalid auth | `401 Unauthorized` |
| Authenticated but forbidden (consent missing, wrong role) | `403 Forbidden` |
| Resource not found | `404 Not Found` |
| Slot already booked (state conflict) | `409 Conflict` |
| Internal LLM / DB error after retries | `502 Bad Gateway` |

---

## Anti-patterns

- ❌ `request.headers.get("X-Foo")` inside a router — write a dependency.
- ❌ `select(Model).where(...)` inline — move it to a service.
- ❌ Raw `dict` request body — define a Pydantic schema in `app/schemas/`.
- ❌ Returning raw ORM objects without `Schema.model_validate(obj)` — silent leakage of internal columns.
- ❌ Swallowing exceptions with `except Exception: pass`.
- ❌ Path parameters that aren't UUIDs / slugs (no opaque integers).

---

## When you're adding a new endpoint

Run `/add-endpoint <domain>` if you want the full scaffold. Manual
checklist:

1. Add request + response schemas in `app/schemas/<domain>.py`.
2. Add the service function in `app/services/<domain>_service.py`.
3. Add the route here in `app/routers/<domain>.py`.
4. Mount the router in `app/main.py` (`app.include_router(...)`).
5. Add a pytest module in `backend/tests/test_<domain>.py`.
6. Update [`backend/ARCHITECTURE.md`](../../ARCHITECTURE.md) §4 router table.
7. Update [`CODE_DOCUMENTATION_REPORT.md`](../../../CODE_DOCUMENTATION_REPORT.md) §2 — add to the relevant API table.

---

## Caregiver-context pitfalls

When you write a new endpoint that exposes patient data:

- **Prefer `/api/patients/me/...`** with `get_active_patient_id` over
  legacy `/{patient_id}/...` paths.
- If you must take `patient_id` in the URL (billing/labs/prescriptions
  legacy style), the frontend has to read `acting ?? selfPatientId` to
  compose it — flag this in the PR description.
- Never combine both: pick header-based context OR id-in-URL, not both.
