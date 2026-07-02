"""Add whatsapp_links table (Aria-on-WhatsApp Phase 2 — identity linking).

Revision ID: 0065_whatsapp_links
Revises: 0064_whatsapp_messages
Create Date: 2026-06-28 10:00:00.000000

Why
---
Phase 1 logs WhatsApp messages with no patient identity at all. Phase 2
resolves a contact's ``wa_id`` to the ``Patient`` row(s) reachable under
that number (reusing the booking flow's existing multi-patient-per-phone
roster) and needs somewhere durable to record that resolution.

Changes:
    - New table ``whatsapp_links``: one row per ``(wa_id, patient_id)``
      pair, written once when a contact is auto-linked (single-patient
      match on an already-registered phone) or resolved via the "who is
      this for?" disambiguation reply (multi-patient match).
    - Unique constraint on ``(wa_id, patient_id)`` — idempotent linking,
      no duplicate rows on repeat inbound traffic from the same contact.
    - Indexes on ``wa_id`` (inbound-message lookup) and ``patient_id``
      (reverse lookup: which numbers resolve to this patient).
    - Portable SQLAlchemy generics only (``sa.Uuid``, ``sa.String``), same
      as 0064.

Rollback:
    ``downgrade()`` drops the table. Link data is not preserved.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0065_whatsapp_links"
down_revision: str | None = "0064_whatsapp_messages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "whatsapp_links",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("wa_id", sa.String(24), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("link_method", sa.String(30), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.UniqueConstraint("wa_id", "patient_id", name="uq_whatsapp_links_wa_id_patient_id"),
    )
    op.create_index("ix_whatsapp_links_wa_id", "whatsapp_links", ["wa_id"])
    op.create_index("ix_whatsapp_links_patient_id", "whatsapp_links", ["patient_id"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_links_patient_id", table_name="whatsapp_links")
    op.drop_index("ix_whatsapp_links_wa_id", table_name="whatsapp_links")
    op.drop_table("whatsapp_links")
