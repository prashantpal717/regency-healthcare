"""Add whatsapp_messages table (Aria-on-WhatsApp Phase 1 — webhook foundation).

Revision ID: 0064_whatsapp_messages
Revises: 0063_voice_calls
Create Date: 2026-06-28 09:00:00.000000

Why
---
Aria-on-WhatsApp wraps the existing stack as a thin channel adapter over the
Meta WhatsApp Cloud API (direct, no BSP). Phase 1 needs a transport-level log
of every inbound/outbound message so the webhook receiver and outbound
sender have somewhere to write — independent of patient identity, which
Phase 2's ``whatsapp_links`` table adds later.

Changes:
    - New table ``whatsapp_messages``: one row per inbound or outbound
      message, keyed by Meta's ``wa_id`` (contact) and (once assigned)
      ``meta_message_id`` (delivery-status correlation + retry dedupe).
    - Portable SQLAlchemy generics only (``sa.Uuid``, ``sa.JSON``,
      ``sa.String``, ``sa.Text``) so SQLite (dev/tests) and Postgres (prod)
      both work.
    - Indexes: ``wa_id`` (conversation lookups), ``meta_message_id`` (unique,
      nullable-safe), ``status`` (delivery-status sweeps), ``created_at``
      (ordering + future retention/erasure jobs).

Rollback:
    ``downgrade()`` drops the table. Message log data is not preserved.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0064_whatsapp_messages"
down_revision: str | None = "0063_voice_calls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "whatsapp_messages",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("wa_id", sa.String(24), nullable=False),
        sa.Column("direction", sa.String(12), nullable=False),
        sa.Column("message_type", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("meta_message_id", sa.String(128), nullable=True),
        sa.Column("template_name", sa.String(64), nullable=True),
        sa.Column("body_text", sa.Text(), nullable=True),
        sa.Column("raw_payload", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index("ix_whatsapp_messages_wa_id", "whatsapp_messages", ["wa_id"])
    op.create_index(
        "ix_whatsapp_messages_meta_message_id",
        "whatsapp_messages",
        ["meta_message_id"],
        unique=True,
    )
    op.create_index("ix_whatsapp_messages_status", "whatsapp_messages", ["status"])
    op.create_index("ix_whatsapp_messages_created_at", "whatsapp_messages", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_messages_created_at", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_status", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_meta_message_id", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_wa_id", table_name="whatsapp_messages")
    op.drop_table("whatsapp_messages")
