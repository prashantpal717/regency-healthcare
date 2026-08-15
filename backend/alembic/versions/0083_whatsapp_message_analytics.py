"""whatsapp_message_analytics — per-turn sentiment, intent, tokens, latency.

Aria-on-WhatsApp Phase 7. One row per analysed message, written only by the
background pipeline.

Revision ID: 0083_whatsapp_message_analytics
Revises: 0082_whatsapp_message_conversation

Why a separate table rather than columns on ``whatsapp_messages``
-----------------------------------------------------------------
The message row is written synchronously by the Meta webhook; this row is
written asynchronously, seconds later. Separate tables mean the background
writer never contends for a row the hot ingress path is writing.

``ON DELETE CASCADE`` on ``message_id`` is what makes the DPDP retention purge
work: dropping a message automatically drops its derived telemetry, so the
purge cannot leave orphaned analytics behind.

Rollback:
    ``downgrade()`` drops the table. Data is not preserved; it is re-derivable
    by re-running the pipeline over retained messages.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0083_whatsapp_message_analytics"
down_revision: str | None = "0082_whatsapp_message_conversation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_message_analytics",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column(
            "message_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("whatsapp_messages.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
            nullable=True,
        ),
        # ── Sentiment ───────────────────────────────────────────────────
        sa.Column("sentiment", sa.String(16), nullable=True),
        sa.Column("sentiment_score", sa.Float(), nullable=True),
        sa.Column("frustration_score", sa.Float(), nullable=True),
        # ── Intent / topic ──────────────────────────────────────────────
        sa.Column("intent", sa.String(60), nullable=True),
        sa.Column("intent_confidence", sa.Float(), nullable=True),
        sa.Column("topic", sa.String(60), nullable=True),
        # ── Quality signals ─────────────────────────────────────────────
        sa.Column("is_fallback", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("fallback_reason", sa.String(40), nullable=True),
        sa.Column(
            "escalation_requested", sa.Boolean(),
            server_default=sa.text("false"), nullable=False,
        ),
        # ── LLM telemetry ───────────────────────────────────────────────
        sa.Column("llm_provider", sa.String(20), nullable=True),
        sa.Column("llm_model", sa.String(80), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_micro_inr", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("llm_latency_ms", sa.Integer(), nullable=True),
        sa.Column("graph_path", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("analyzer", sa.String(20), nullable=True),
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
        "ix_whatsapp_message_analytics_conversation_id",
        "whatsapp_message_analytics",
        ["conversation_id"],
    )
    op.create_index(
        "ix_whatsapp_message_analytics_intent", "whatsapp_message_analytics", ["intent"]
    )
    # The drain sweeper's only query: WHERE processing_status = 'pending'.
    op.create_index(
        "ix_whatsapp_message_analytics_processing_status",
        "whatsapp_message_analytics",
        ["processing_status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_message_analytics_processing_status",
        table_name="whatsapp_message_analytics",
    )
    op.drop_index(
        "ix_whatsapp_message_analytics_intent", table_name="whatsapp_message_analytics"
    )
    op.drop_index(
        "ix_whatsapp_message_analytics_conversation_id",
        table_name="whatsapp_message_analytics",
    )
    op.drop_table("whatsapp_message_analytics")
