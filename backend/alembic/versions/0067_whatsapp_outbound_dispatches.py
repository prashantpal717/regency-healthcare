"""Add whatsapp_outbound_dispatches table (Aria-on-WhatsApp Phase 5 — outbound reminders).

Revision ID: 0067_whatsapp_outbound_dispatches
Revises: 0066_whatsapp_noshow_checks
Create Date: 2026-06-30 12:00:00.000000

Why
---
Phase 5's sweep-driven reminders (billing past-due, refill-due, pharmacy
ready) need a durable, per-entity idempotency key so the scheduler job never
re-sends a reminder for the same invoice / medication / fulfilment — the same
role ``whatsapp_noshow_checks`` plays for the no-show cycle, generalised
across three use cases via a ``(use_case, entity_id)`` pair.

Changes:
    - New table ``whatsapp_outbound_dispatches``: one row per handled
      (use_case, entity) pair.
    - Unique constraint on ``(use_case, entity_id)`` — the idempotency key.
    - Index on ``patient_id`` (per-patient lookups / DPDP erasure).
    - Portable SQLAlchemy generics only (``sa.Uuid``, ``sa.String``), same as
      0064/0065/0066.

Rollback:
    ``downgrade()`` drops the table. Dispatch-ledger data is not preserved.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0067_whatsapp_outbound_dispatches"
down_revision: str | None = "0066_whatsapp_noshow_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "whatsapp_outbound_dispatches",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("use_case", sa.String(40), nullable=False),
        sa.Column("entity_id", _UUID, nullable=False),
        sa.Column("patient_id", _UUID, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("wa_id", sa.String(24), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.UniqueConstraint(
            "use_case", "entity_id", name="uq_whatsapp_outbound_dispatch_use_case_entity"
        ),
    )
    op.create_index(
        "ix_whatsapp_outbound_dispatches_patient_id",
        "whatsapp_outbound_dispatches", ["patient_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_outbound_dispatches_patient_id",
        table_name="whatsapp_outbound_dispatches",
    )
    op.drop_table("whatsapp_outbound_dispatches")
