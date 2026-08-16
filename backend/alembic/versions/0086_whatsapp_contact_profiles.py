"""whatsapp_contact_profiles — per-wa_id engagement + lifecycle rollup.

Aria-on-WhatsApp Phase 7. Entirely derived from the conversation/message
tables, so it can be dropped and rebuilt at any time; it exists because the
Overview tab would otherwise aggregate the full message history on every load.

Revision ID: 0086_whatsapp_contact_profiles
Revises: 0085_whatsapp_analytics_events

DPDP note:
    ``display_name`` is Meta's contact profile name — personal data — and is
    nulled by ``whatsapp_retention_service`` on the free-text purge clock. The
    counters and scores are derived aggregates and are retained.

Rollback:
    ``downgrade()`` drops the table. Data is not preserved; it is fully
    re-derivable by ``scripts/backfill_whatsapp_conversations.py``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0086_whatsapp_contact_profiles"
down_revision: str | None = "0085_whatsapp_analytics_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_contact_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        # Uniqueness is enforced by the unique INDEX below rather than a named
        # UNIQUE constraint, matching what the ORM's ``unique=True, index=True``
        # emits — declaring both would leave the model and schema permanently
        # out of sync in ``alembic check``.
        sa.Column("wa_id", sa.String(24), nullable=False),
        sa.Column(
            "patient_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("patients.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("display_name", sa.String(120), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "conversation_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("message_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "escalation_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("booking_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "negative_conversation_count", sa.Integer(),
            server_default=sa.text("0"), nullable=False,
        ),
        sa.Column("preferred_language", sa.String(16), nullable=True),
        sa.Column("avg_sentiment_score", sa.Float(), nullable=True),
        sa.Column("opted_in", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lifecycle_stage", sa.String(24), server_default="new", nullable=False),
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
        "ix_whatsapp_contact_profiles_wa_id",
        "whatsapp_contact_profiles",
        ["wa_id"],
        unique=True,
    )
    op.create_index(
        "ix_whatsapp_contact_profiles_patient_id", "whatsapp_contact_profiles", ["patient_id"]
    )
    op.create_index(
        "ix_whatsapp_contact_profiles_last_seen_at",
        "whatsapp_contact_profiles",
        ["last_seen_at"],
    )
    op.create_index(
        "ix_whatsapp_contact_profiles_lifecycle_stage",
        "whatsapp_contact_profiles",
        ["lifecycle_stage"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_contact_profiles_lifecycle_stage", table_name="whatsapp_contact_profiles"
    )
    op.drop_index(
        "ix_whatsapp_contact_profiles_last_seen_at", table_name="whatsapp_contact_profiles"
    )
    op.drop_index(
        "ix_whatsapp_contact_profiles_patient_id", table_name="whatsapp_contact_profiles"
    )
    op.drop_index("ix_whatsapp_contact_profiles_wa_id", table_name="whatsapp_contact_profiles")
    op.drop_table("whatsapp_contact_profiles")
