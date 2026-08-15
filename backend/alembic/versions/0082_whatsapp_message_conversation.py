"""whatsapp_messages.conversation_id / seq — link the transport log to conversations.

Aria-on-WhatsApp Phase 7. Two additive nullable columns plus the composite
index the conversation drill-down reads through.

Revision ID: 0082_whatsapp_message_conversation
Revises: 0081_whatsapp_conversations

Why both columns are nullable
-----------------------------
``whatsapp_messages`` rows are written synchronously inside the Meta webhook
request, before the 200 ack that keeps the subscription alive. The analytics
stitcher assigns these columns from a background task seconds later. A NOT NULL
constraint would force conversation resolution into the webhook request — the
exact latency this design exists to avoid — and would require backfilling every
historical row before the migration could even apply.

``ON DELETE SET NULL`` (not CASCADE) is deliberate: deleting a derived
conversation row must never delete the transport log it was derived from.

Rollback:
    ``downgrade()`` drops both columns. The messages themselves are untouched.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0082_whatsapp_message_conversation"
down_revision: str | None = "0081_whatsapp_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "whatsapp_messages",
        sa.Column("conversation_id", sa.Uuid(as_uuid=True, native_uuid=True), nullable=True),
    )
    op.add_column("whatsapp_messages", sa.Column("seq", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_whatsapp_messages_conversation_id",
        "whatsapp_messages",
        "whatsapp_conversations",
        ["conversation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_whatsapp_messages_conversation_id", "whatsapp_messages", ["conversation_id"]
    )
    # Backs both the stitcher's per-contact scan and the thread view's ordering.
    op.create_index(
        "ix_whatsapp_messages_wa_id_created_at", "whatsapp_messages", ["wa_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_whatsapp_messages_wa_id_created_at", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_conversation_id", table_name="whatsapp_messages")
    op.drop_constraint(
        "fk_whatsapp_messages_conversation_id", "whatsapp_messages", type_="foreignkey"
    )
    op.drop_column("whatsapp_messages", "seq")
    op.drop_column("whatsapp_messages", "conversation_id")
