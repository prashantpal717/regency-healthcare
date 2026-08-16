"""whatsapp_conversation_analytics — derived intelligence per conversation.

Aria-on-WhatsApp Phase 7. One row per conversation, created ``pending`` at
stitch time and upgraded in place by the offline-first pipeline.

Revision ID: 0084_whatsapp_conversation_analytics
Revises: 0083_whatsapp_message_analytics

DPDP note:
    ``summary``, ``unresolved_query`` and ``entities`` are free text derived
    from patient messages, so they are personal data and are nulled by
    ``whatsapp_retention_service`` on the same clock as the messages. Every
    other column here is a derived score or label and is retained long-term so
    historical trends survive the purge.

Rollback:
    ``downgrade()`` drops the table. Data is not preserved.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0084_whatsapp_conversation_analytics"
down_revision: str | None = "0083_whatsapp_message_analytics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_conversation_analytics",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("primary_intent", sa.String(60), nullable=True),
        sa.Column("intent_path", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("overall_sentiment", sa.String(16), nullable=True),
        sa.Column("sentiment_score", sa.Float(), nullable=True),
        sa.Column("sentiment_trajectory", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("resolution", sa.String(16), nullable=True),
        # ── Free text (purged on the message retention clock) ───────────
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("unresolved_query", sa.Text(), nullable=True),
        sa.Column("entities", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("topics", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("flags", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("csat_score", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(20), nullable=True),
        sa.Column("model_used", sa.String(80), nullable=True),
        sa.Column(
            "processing_status", sa.String(16), server_default="pending", nullable=False
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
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
        "ix_whatsapp_conversation_analytics_primary_intent",
        "whatsapp_conversation_analytics",
        ["primary_intent"],
    )
    op.create_index(
        "ix_whatsapp_conversation_analytics_overall_sentiment",
        "whatsapp_conversation_analytics",
        ["overall_sentiment"],
    )
    op.create_index(
        "ix_whatsapp_conversation_analytics_resolution",
        "whatsapp_conversation_analytics",
        ["resolution"],
    )
    op.create_index(
        "ix_whatsapp_conversation_analytics_processing_status",
        "whatsapp_conversation_analytics",
        ["processing_status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_conversation_analytics_processing_status",
        table_name="whatsapp_conversation_analytics",
    )
    op.drop_index(
        "ix_whatsapp_conversation_analytics_resolution",
        table_name="whatsapp_conversation_analytics",
    )
    op.drop_index(
        "ix_whatsapp_conversation_analytics_overall_sentiment",
        table_name="whatsapp_conversation_analytics",
    )
    op.drop_index(
        "ix_whatsapp_conversation_analytics_primary_intent",
        table_name="whatsapp_conversation_analytics",
    )
    op.drop_table("whatsapp_conversation_analytics")
