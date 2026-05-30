# Backend Models — Claude Code Context

Loaded automatically when working in `backend/app/models/**`.
Inherits [`backend/CLAUDE.md`](../../CLAUDE.md) and root rules.

---

## The one rule

**Portable SQLAlchemy types only.** Code must run on Postgres in
production AND SQLite locally + in tests. Two consequences:

- ✅ `sa.Uuid(as_uuid=True, native_uuid=True)`
- ✅ `sa.JSON` (not `JSONB`)
- ✅ `sa.String(length=...)`, `sa.Text`, `sa.Float`, `sa.Integer`, `sa.Boolean`, `sa.Date`, `sa.DateTime(timezone=True)`, `sa.Enum(MyEnum, name="myenum", native_enum=False)`
- ❌ `from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY, INET, ...`

Use `String(45)` for IP addresses (covers IPv6). Use `JSON` for
arrays / nested data. Cast in the service layer if you need typed
access.

---

## Canonical model shape

```python
"""One-paragraph module docstring — what this domain row represents
and any unusual constraints to know about.

Example: a row in this table is created when X happens; the
``foo_status`` column is the state machine driven by ``foo_service``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


class Foo(Base, TimestampMixin):
    """One-line summary used by IDEs + Sphinx."""

    __tablename__ = "foos"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # ... TimestampMixin adds created_at + updated_at automatically
```

`TimestampMixin` (in `app/database.py`) gives every model `created_at`
and `updated_at` for free. Use it unless you have a documented reason
not to (e.g., the `audit_logs` table is append-only and doesn't want
`updated_at`).

---

## Foreign keys & relationships

- Always index FK columns: `nullable=False, index=True`.
- Cascade deletes on weak children only (line items, attachments).
  Never on patient / appointment / clinical rows — those need explicit
  service-level deletion with audit.
- Bidirectional relationships only when you actually use them — half
  the time the back-ref is dead weight.

---

## Enums

Use Python `enum.Enum` + `sa.Enum(MyEnum, name="myenum", native_enum=False)`:

```python
import enum

class FooStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    closed = "closed"

class Foo(Base, TimestampMixin):
    status: Mapped[FooStatus] = mapped_column(
        sa.Enum(FooStatus, name="foostatus", native_enum=False),
        nullable=False, default=FooStatus.draft,
    )
```

`native_enum=False` is critical — SQLite has no native ENUM type, so
this stores the value as a `VARCHAR` everywhere.

---

## Adding a model = adding a migration

When you create or change a model, you owe a migration. Workflow:

```bash
cd backend
alembic revision --autogenerate -m "verb_noun"   # e.g. "add_foo_table"
# Open the generated file in alembic/versions/, clean up autogenerate noise
alembic upgrade head                              # apply locally
```

Then update the migration list in
[`backend/ARCHITECTURE.md §6`](../../ARCHITECTURE.md#6-models--migrations)
and the data-model catalogue in
[`CODE_DOCUMENTATION_REPORT.md §3`](../../../CODE_DOCUMENTATION_REPORT.md#3-data-models--database-schema).

---

## Schema-vs-model split

Pydantic schemas (`app/schemas/`) are the **wire format**.
SQLAlchemy models (`app/models/`) are the **storage format**. They
differ on purpose:

- Models carry FKs, indexes, defaults, timestamps. Schemas don't.
- Models can have private columns (e.g. `password_hash`) that schemas
  omit.
- Update flow: `Model.model_validate(orm_row)` in the router (after
  the service returns) — NOT `from_orm` which is Pydantic v1.

---

## Caregiver-aware columns

Two model fields hold the cross-cutting caregiver state:

- `Patient.user_id` is **nullable** (since migration 0010). A dependent
  Patient row without its own User account is legitimate.
- `Patient.emergency_contact` (JSON) stores the dependent's phone when
  no User is created. Read it in `caregiver_service.request_consent_otp`.

Never re-tighten `Patient.user_id` to NOT NULL — would break dependents.

---

## Anti-patterns

- ❌ `from sqlalchemy.dialects.postgresql import ...` — breaks SQLite.
- ❌ Storing money as `Float` — use `Integer` paise (preferred, matches `drug_master.mrp_paise` / `inventory_batches.cost_price_paise`) or `Numeric(12, 2)`. Convert to rupees in the schema/serializer layer.
- ❌ Storing enum values as raw `String` — define an `enum.Enum` and use `sa.Enum(..., native_enum=False)`.
- ❌ `default=func.now()` on `DateTime` without `server_default=...` too — autogenerated migrations get confused.
- ❌ Polymorphic inheritance — keep tables flat; we don't need it here.
- ❌ `__init__` overrides on a model — SQLAlchemy handles construction.
- ❌ `metadata=` on `AuditLog(...)` — the Python attribute is `metadata_` (trailing underscore to avoid shadowing the SQLAlchemy `Base.metadata` registry). DB column is still `metadata`.

## Migration-file gotchas (learned the hard way)

- **Boolean defaults** → `sa.text("true")` / `sa.text("false")`. The integer form (`sa.text("1")`/`sa.text("0")`) is silently accepted by SQLite but rejected by Postgres at apply time with `InvalidTextRepresentation`. 0001 was retroactively patched on May 27 2026.
- **Revision ID length** → `alembic_version.version_num` is `VARCHAR(32)`. `0007_patient_address_and_consents` (33 chars) had to be renamed to `0007_patient_address_consents` (29). When in doubt count the chars before naming.
- **Reservation columns** when extending an existing table — use a separate `op.add_column()` per column with a `server_default` literal so existing rows get a value. Drop the server-default in the same migration if you don't want it to stick around (`op.alter_column(..., server_default=None)`).
