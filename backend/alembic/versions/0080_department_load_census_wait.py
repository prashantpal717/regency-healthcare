"""department_load_census_wait — real patient/wait figures per department.

``department_loads.load_percent`` already existed; the dashboard's
"N patients, average wait M minutes" sub-line was previously hardcoded to
0 in the API schema because the ORM only stored the load %. This adds the
two backing columns so real figures can be seeded and served.

Revision ID: 0080_department_load_census_wait
Revises: 0079_feedback_phase4

Rollback:
    ``downgrade()`` drops both columns. Data is not preserved.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0080_department_load_census_wait"
down_revision: str | None = "0079_feedback_phase4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "department_loads",
        sa.Column("current_patients", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "department_loads",
        sa.Column("average_wait_minutes", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("department_loads", "average_wait_minutes")
    op.drop_column("department_loads", "current_patients")
