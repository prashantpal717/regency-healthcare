"""housekeeping_tasks — bed-turnover dispatch queue (IPD portal G5).

``BedStatus.cleaning`` already exists but nothing dispatches or tracks the
turnover work, so beds can sit dirty with no accountability. This table is
the dispatched task: created when a bed is released to ``cleaning``
(discharge/transfer), completed by housekeeping staff, which is what flips
the bed back to ``vacant`` (see ``ipd_housekeeping_service.complete_task``)
— a bed is never silently re-bookable mid-turnover.

Revision ID: 0073_housekeeping_tasks
Revises: 0072_bed_class_tariffs
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0073_housekeeping_tasks"
down_revision: str | None = "0072_bed_class_tariffs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "housekeeping_tasks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("bed_id", _UUID, sa.ForeignKey("beds.id"), nullable=False),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("assigned_to", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_housekeeping_tasks_bed_id", "housekeeping_tasks", ["bed_id"])
    op.create_index("ix_housekeeping_tasks_status", "housekeeping_tasks", ["status"])


def downgrade() -> None:
    op.drop_index("ix_housekeeping_tasks_status", table_name="housekeeping_tasks")
    op.drop_index("ix_housekeeping_tasks_bed_id", table_name="housekeeping_tasks")
    op.drop_table("housekeeping_tasks")
