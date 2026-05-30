"""Add is_blocked + block_reason columns to slots (M19.9 Phase 1).

Why
---
The doctor portal's `/schedule` view needs three slot states:
``AVAILABLE``, ``BOOKED``, ``BLOCKED``. The existing schema only tracks
``is_booked`` (boolean) — there was no way to mark a slot as "blocked
by the doctor for a lunch break / personal reason" while keeping it
distinct from booked slots.

What ships here
---------------
- ``slots.is_blocked  BOOLEAN NOT NULL DEFAULT FALSE``
- ``slots.block_reason VARCHAR(200) NULL``

State machine after this migration:
- ``is_booked=False, is_blocked=False`` → AVAILABLE
- ``is_booked=True``                   → BOOKED (appointment_id set)
- ``is_blocked=True``                  → BLOCKED (block_reason describes why)

Mutually exclusive between BOOKED and BLOCKED is enforced in the
service layer (you cannot block a booked slot; toggling away from
booked needs an appointment cancel first).

Phase 1 of the doctor self-service availability workflow (see
CODE_DOCUMENTATION_REPORT.md §M19.9). Phases 2–4 will add a
``doctor_availability_requests`` table for the admin-approval workflow
and a ``doctor_weekly_templates`` table for the editor.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "0012_slot_block_columns"
down_revision = "0011_pharmacy_mvp_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("slots") as batch:
        batch.add_column(
            sa.Column(
                "is_blocked",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch.add_column(sa.Column("block_reason", sa.String(length=200), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("slots") as batch:
        batch.drop_column("block_reason")
        batch.drop_column("is_blocked")
