"""Add whatsapp_noshow_checks table (Aria-on-WhatsApp Phase 3 — no-show prevention).

Revision ID: 0066_whatsapp_noshow_checks
Revises: 0065_whatsapp_links
Create Date: 2026-06-28 12:00:00.000000

Why
---
Phase 3 needs a durable, per-appointment idempotency key for the T-2h send /
T-30m nudge / T-15m escalate reminder cycle the 15-minute scheduler job runs
— driven by row *existence and status*, not narrow time windows, so a
delayed scheduler tick still resolves every appointment correctly instead of
silently skipping a step.

Changes:
    - New table ``whatsapp_noshow_checks``: one row per appointment that has
      entered the no-show check window.
    - Unique constraint on ``appointment_id`` — exactly one check per
      appointment; its absence is the scheduler's "not yet checked" signal.
    - Indexes on ``appointment_id`` (already unique-indexed), ``patient_id``,
      and ``wa_id`` (inbound-reply routing).
    - Portable SQLAlchemy generics only (``sa.Uuid``, ``sa.String``), same as
      0064/0065.

Rollback:
    ``downgrade()`` drops the table. Check-cycle data is not preserved.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0066_whatsapp_noshow_checks"
down_revision: str | None = "0065_whatsapp_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "whatsapp_noshow_checks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "appointment_id", _UUID,
            sa.ForeignKey("appointments.id", ondelete="CASCADE"),
            nullable=False, unique=True,
        ),
        sa.Column(
            "patient_id", _UUID,
            sa.ForeignKey("patients.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("wa_id", sa.String(24), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("nudged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_source", sa.String(20), nullable=True),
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
        "ix_whatsapp_noshow_checks_appointment_id",
        "whatsapp_noshow_checks", ["appointment_id"], unique=True,
    )
    op.create_index(
        "ix_whatsapp_noshow_checks_patient_id", "whatsapp_noshow_checks", ["patient_id"]
    )
    op.create_index(
        "ix_whatsapp_noshow_checks_wa_id", "whatsapp_noshow_checks", ["wa_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_whatsapp_noshow_checks_wa_id", table_name="whatsapp_noshow_checks")
    op.drop_index("ix_whatsapp_noshow_checks_patient_id", table_name="whatsapp_noshow_checks")
    op.drop_index(
        "ix_whatsapp_noshow_checks_appointment_id", table_name="whatsapp_noshow_checks"
    )
    op.drop_table("whatsapp_noshow_checks")
