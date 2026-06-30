"""Add whatsapp_outbound_queue table (Aria-on-WhatsApp Phase 6 — background dispatcher).

Revision ID: 0068_whatsapp_outbound_queue
Revises: 0067_whatsapp_outbound_dispatches
Create Date: 2026-06-30 14:00:00.000000

Why
---
Phase 6 moves notification-driven WhatsApp sends off the request path: a
notification enqueues a row here (DB-only, instant) and a background worker
drains it with retry + backoff, so a slow Meta Graph call never adds latency to
the lab-staff release or patient booking that triggered it.

Changes:
    - New table ``whatsapp_outbound_queue``: one row per queued send.
    - Indexes on ``status`` and ``next_attempt_at`` (the worker's due-rows
      query) and ``patient_id``.
    - Portable SQLAlchemy generics only (``sa.Uuid`` / ``sa.String`` /
      ``sa.JSON``), same as 0064–0067.

Rollback:
    ``downgrade()`` drops the table. Queued (unsent) rows are not preserved.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0068_whatsapp_outbound_queue"
down_revision: str | None = "0067_whatsapp_outbound_dispatches"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "whatsapp_outbound_queue",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("action_url", sa.String(512), nullable=True),
        sa.Column("payload", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_whatsapp_outbound_queue_patient_id", "whatsapp_outbound_queue", ["patient_id"]
    )
    op.create_index(
        "ix_whatsapp_outbound_queue_status", "whatsapp_outbound_queue", ["status"]
    )
    op.create_index(
        "ix_whatsapp_outbound_queue_next_attempt_at",
        "whatsapp_outbound_queue", ["next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_outbound_queue_next_attempt_at", table_name="whatsapp_outbound_queue"
    )
    op.drop_index("ix_whatsapp_outbound_queue_status", table_name="whatsapp_outbound_queue")
    op.drop_index(
        "ix_whatsapp_outbound_queue_patient_id", table_name="whatsapp_outbound_queue"
    )
    op.drop_table("whatsapp_outbound_queue")
