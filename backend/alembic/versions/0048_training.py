"""HR programme Phase 2 — Training / L&D.

Adds the course catalogue (``training_courses``), scheduled offerings
(``training_sessions``) and per-employee nomination/completion records
(``training_records``, which denormalise ``course_title`` + ``is_mandatory``
and store the computed ``expires_on``). Completed non-expired mandatory
training feeds the NABH HRM.TRAINING evidence element (A3). Portable
SQLAlchemy 2 types only. See ``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0048_training"
down_revision: str | None = "0047_performance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "training_courses",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(16), server_default="clinical", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_mandatory", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("validity_days", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "training_sessions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("course_id", _UUID, sa.ForeignKey("training_courses.id"), nullable=False),
        sa.Column("scheduled_on", sa.Date(), nullable=True),
        sa.Column("faculty", sa.String(160), nullable=True),
        sa.Column("venue", sa.String(160), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(12), server_default="scheduled", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_training_sessions_course_id", "training_sessions", ["course_id"])

    op.create_table(
        "training_records",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("course_id", _UUID, sa.ForeignKey("training_courses.id"), nullable=False),
        sa.Column("session_id", _UUID, sa.ForeignKey("training_sessions.id"), nullable=True),
        sa.Column("course_title", sa.String(200), nullable=False),
        sa.Column("is_mandatory", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(12), server_default="nominated", nullable=False),
        sa.Column("completed_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_training_records_employee_id", "training_records", ["employee_id"])
    op.create_index("ix_training_records_course_id", "training_records", ["course_id"])


def downgrade() -> None:
    op.drop_index("ix_training_records_course_id", table_name="training_records")
    op.drop_index("ix_training_records_employee_id", table_name="training_records")
    op.drop_table("training_records")
    op.drop_index("ix_training_sessions_course_id", table_name="training_sessions")
    op.drop_table("training_sessions")
    op.drop_table("training_courses")
