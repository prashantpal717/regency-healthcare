"""whatsapp_analytics_events — append-only funnel / drop-off events.

Aria-on-WhatsApp Phase 7. Drop-off analysis needs to know a contact reached
"picked a doctor" and never reached "confirmed" — a fact no individual message
row states, which is why this cannot be derived from ``whatsapp_messages``.

Revision ID: 0085_whatsapp_analytics_events
Revises: 0084_whatsapp_conversation_analytics

Notes:
    Append-only by contract: rows are never updated. A funnel is a record of
    what happened, and mutating history silently rewrites past conversion
    numbers.

    ``event_metadata`` carries non-PII context only (doctor id, specialty,
    template name), never message bodies — this table is deliberately kept off
    the free-text purge path so long-range funnel trends survive retention.

    The column is named ``event_metadata`` rather than ``metadata`` because
    ``metadata`` is reserved on SQLAlchemy's declarative Base.

Rollback:
    ``downgrade()`` drops the table. Data is not preserved and is NOT
    re-derivable — funnel events are only emitted live.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0085_whatsapp_analytics_events"
down_revision: str | None = "0084_whatsapp_conversation_analytics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_analytics_events",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("wa_id", sa.String(24), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("step", sa.Integer(), nullable=True),
        sa.Column("event_metadata", sa.JSON(), server_default="{}", nullable=False),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_whatsapp_analytics_events_event_type", "whatsapp_analytics_events", ["event_type"]
    )
    op.create_index(
        "ix_whatsapp_analytics_events_wa_id", "whatsapp_analytics_events", ["wa_id"]
    )
    op.create_index(
        "ix_whatsapp_analytics_events_conversation_id",
        "whatsapp_analytics_events",
        ["conversation_id"],
    )
    op.create_index(
        "ix_whatsapp_analytics_events_occurred_at",
        "whatsapp_analytics_events",
        ["occurred_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_analytics_events_occurred_at", table_name="whatsapp_analytics_events"
    )
    op.drop_index(
        "ix_whatsapp_analytics_events_conversation_id",
        table_name="whatsapp_analytics_events",
    )
    op.drop_index("ix_whatsapp_analytics_events_wa_id", table_name="whatsapp_analytics_events")
    op.drop_index(
        "ix_whatsapp_analytics_events_event_type", table_name="whatsapp_analytics_events"
    )
    op.drop_table("whatsapp_analytics_events")
