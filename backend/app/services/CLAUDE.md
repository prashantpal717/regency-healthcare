# Backend Services — Claude Code Context

Loaded automatically when working in `backend/app/services/**`.
Inherits [`backend/CLAUDE.md`](../../CLAUDE.md) and root rules.

---

## The one rule

**Services are vendor-agnostic business logic.** They take typed
inputs (UUIDs, Pydantic schemas, primitives, `AsyncSession`) and
return typed outputs. They do **NOT** import:

- ❌ `from fastapi import ...`
- ❌ `from starlette.requests import Request`
- ❌ `from anthropic import Anthropic` (use `app.ai.get_llm_client()`)
- ❌ `from openai import OpenAI` (use `app.aria.*` or `app.ai.health_insights.*`)
- ❌ Anything from `app.routers.*` (services are below routers in the dep graph)

This keeps services unit-testable without `TestClient`, and swappable
between transports (FastAPI today, Celery worker tomorrow, gRPC the
day after).

---

## Canonical service shape

```python
# app/services/foo_service.py
"""Foo domain — business logic for bar and baz operations.

Routers in app/routers/foo.py call these. Tests in
backend/tests/test_foo.py call them directly without spinning up the
HTTP layer.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.foo import Foo
from app.schemas.foo import FooRequest

log = structlog.get_logger()


async def create_bar(
    patient_id: UUID,
    payload: FooRequest,
    db: AsyncSession,
) -> Foo:
    """Create a bar for the given patient.

    Raises:
        PermissionError: when bar already exists and is locked.
        ValueError: when payload fails business validation.
    """
    existing = (
        await db.execute(select(Foo).where(Foo.patient_id == patient_id))
    ).scalar_one_or_none()
    if existing and existing.is_locked:
        raise PermissionError("Bar is locked for this patient")

    foo = Foo(patient_id=patient_id, ...)
    db.add(foo)
    await db.commit()
    await db.refresh(foo)
    log.info("foo_created", patient_id=str(patient_id))
    return foo
```

Return ORM objects or plain dicts — the router does the Pydantic
validation step.

---

## Error contract

Services raise **domain exceptions**, never `HTTPException`. The router
translates:

| Raise in service | Router maps to |
|---|---|
| `ValueError`                | `400 Bad Request` |
| `PermissionError`           | `403 Forbidden` |
| `LookupError` / return None | `404 Not Found` (router decides which) |
| `ConflictError` (define if needed) | `409 Conflict` |

For complex domain errors define a small exception class at the top of
the service module — don't reach for an extra dependency.

---

## Database & transactions

- Every service function takes `db: AsyncSession` last.
- Commit at the boundary of one logical operation — services own their
  commits; routers don't commit.
- For multi-step writes, wrap in `async with db.begin():` only when
  you genuinely need a nested transaction. SQLAlchemy 2.0 async
  sessions already use auto-begin.
- Use `scalars().first()` over `scalar_one_or_none()` when the row
  might legitimately not be unique (see caregiver/Patient note).

---

## Logging

Always `structlog` with structured key=value:

```python
log.info("appointment_booked", patient_id=str(patient_id), doctor_id=str(doctor_id), slot_id=str(slot_id))
```

Never log PII directly. Phone numbers → `_mask_phone()`. Names → omit
or hash. The `audit_logs` table captures the regulatory trail; logs
are for engineers.

---

## When you need an LLM

| Need | Use |
|---|---|
| Doctor portal AI (SOAP, brief, drug interactions, discharge) | `from app.ai import get_llm_client` → SSE-stream from there |
| Aria chatbot turn | `from app.aria.graph import build_aria_graph` |
| Patient health insights | `from app.ai.health_insights.graph import build_insights_graph` |
| Doctor lookup inside Aria booking | `from app.aria.doctor_lookup import ...` |

Never call `openai.OpenAI()` or `anthropic.Anthropic()` directly from
a service — those clients live in `app/ai/` and `app/aria/` so demo
mode keeps working.

---

## Caregiver audit pattern

When you mutate something the caregiver did *for* a dependent, write
an audit row:

```python
from app.services.caregiver_service import write_audit

await write_audit(
    db=db,
    caregiver_user_id=caregiver_id,
    dependent_patient_id=dependent_id,
    action="profile.update",      # use namespaced verbs
    detail={"changed_fields": list(changed.keys())},
)
```

This is in addition to whatever `AuditMiddleware` writes automatically
for `/api/patients/*` mutations.

---

## Anti-patterns

- ❌ Importing `fastapi` for the `HTTPException` shortcut — raise a domain exception, let the router translate.
- ❌ Reading `os.environ` directly — use `from app.config import settings`.
- ❌ Synchronous `requests.get()` — use `httpx.AsyncClient`.
- ❌ Global mutable state (caches, counters) — use Redis or pass it in.
- ❌ Returning Pydantic schemas — return ORM / dict, let the router serialise.
