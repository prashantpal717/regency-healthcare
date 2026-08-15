"""whatsapp_conversations — the session spine for the WhatsApp analytics dashboard.

Aria-on-WhatsApp Phase 7. The channel logged every message from Phase 1 but had
no notion of a *conversation*; this table adds it. Grain is Meta's 24h
customer-service window, so one row is one Meta-billed conversation.

Revision ID: 0081_whatsapp_conversations
Revises: 0080_department_load_census_wait

Notes:
    ``patient_id`` is nullable with ``ON DELETE SET NULL`` — an unlinked contact
    still has valid conversations, and deleting a patient must not vaporise the
    aggregate volume history the dashboard reports on.

    Booleans use ``sa.text("false")``, never ``sa.text("0")`` — integer defaults
    on boolean columns break fresh Postgres deploys with DatatypeMismatchError
    (see .claude/rules/migrations-portability.md).

Rollback:
    ``downgrade()`` drops the table and its indexes. Data is not preserved;
    conversations are fully derivable from ``whatsapp_messages`` via
    ``scripts/backfill_whatsapp_conversations.py``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0081_whatsapp_conversations"
down_revision: str | None = "0080_department_load_census_wait"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_conversations",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column("wa_id", sa.String(24), nullable=False),
        sa.Column(
            "patient_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("patients.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("entry_stage", sa.String(24), nullable=True),
        sa.Column("end_reason", sa.String(24), nullable=True),
        # ── Timing ──────────────────────────────────────────────────────
        sa.Column(
            "started_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "last_message_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        # ── Volume ──────────────────────────────────────────────────────
        sa.Column("message_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("inbound_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("outbound_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("turn_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("language", sa.String(16), nullable=True),
        # ── Quality ─────────────────────────────────────────────────────
        sa.Column("escalated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("escalation_reason", sa.String(120), nullable=True),
        sa.Column("fallback_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("resolution", sa.String(16), nullable=True),
        # ── Cost ────────────────────────────────────────────────────────
        sa.Column("prompt_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_micro_inr", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index("ix_whatsapp_conversations_wa_id", "whatsapp_conversations", ["wa_id"])
    op.create_index(
        "ix_whatsapp_conversations_patient_id", "whatsapp_conversations", ["patient_id"]
    )
    op.create_index("ix_whatsapp_conversations_status", "whatsapp_conversations", ["status"])
    op.create_index(
        "ix_whatsapp_conversations_started_at", "whatsapp_conversations", ["started_at"]
    )
    # The stitcher's hot lookup: "is there an open conversation for this wa_id?"
    op.create_index(
        "ix_whatsapp_conversations_wa_id_last_message_at",
        "whatsapp_conversations",
        ["wa_id", "last_message_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_conversations_wa_id_last_message_at", table_name="whatsapp_conversations"
    )
    op.drop_index("ix_whatsapp_conversations_started_at", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_status", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_patient_id", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_wa_id", table_name="whatsapp_conversations")
    op.drop_table("whatsapp_conversations")
