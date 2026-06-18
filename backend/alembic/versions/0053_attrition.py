"""HR programme Phase 2 — Attrition prediction.

Adds the attrition-risk register (``attrition_risks``) — a heuristic flight-risk
score per employee with an AI-drafted, HITL-gated retention action. Portable
SQLAlchemy 2 types only. See ``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0053_attrition"
down_revision: str | None = "0052_exit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "attrition_risks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("score", sa.Float(), server_default="0", nullable=False),
        sa.Column("band", sa.String(8), server_default="low", nullable=False),
        sa.Column("factors", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=True),
        sa.Column("ai_action_status", sa.String(10), server_default="none", nullable=False),
        sa.Column("status", sa.String(14), server_default="open", nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_scan_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_attrition_risks_employee_id", "attrition_risks", ["employee_id"])


def downgrade() -> None:
    op.drop_index("ix_attrition_risks_employee_id", table_name="attrition_risks")
    op.drop_table("attrition_risks")
