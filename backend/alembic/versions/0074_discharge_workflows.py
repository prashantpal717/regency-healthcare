"""discharge_workflows + discharge_summaries — milestone discharge (IPD portal G6).

Discharge today is a single status flip. This migration adds the
milestone-driven discharge machine: a `discharge_workflows` row per
admission with four clearance gates (nursing/pharmacy/lab/billing, each
with an actor + timestamp) plus a `gate_pass_no`, and a
`discharge_summaries` row for the AI-drafted, doctor-signed clinical
document (HITL hard rule 2 — `ai_draft` is never treated as final;
`final_text` is populated only on sign).

`ipd_discharge_service.finalize` is the only path that may call
`ipd_service.discharge_admission` for a workflow-backed discharge — it
requires all four clearances `cleared` and the summary `accepted`.

Revision ID: 0074_discharge_workflows
Revises: 0073_housekeeping_tasks
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0074_discharge_workflows"
down_revision: str | None = "0073_housekeeping_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "discharge_workflows",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False, unique=True
        ),
        sa.Column("state", sa.String(20), server_default="initiated", nullable=False),
        sa.Column("initiated_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("initiated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("nursing_status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("nursing_cleared_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("nursing_cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pharmacy_status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("pharmacy_cleared_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("pharmacy_cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lab_status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("lab_cleared_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("lab_cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("billing_status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("billing_cleared_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("billing_cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("gate_pass_no", sa.String(30), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_discharge_workflows_state", "discharge_workflows", ["state"])
    op.create_index("ix_discharge_workflows_gate_pass_no", "discharge_workflows", ["gate_pass_no"])

    op.create_table(
        "discharge_summaries",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False, unique=True
        ),
        sa.Column("ai_draft", sa.Text(), nullable=True),
        sa.Column("final_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(10), server_default="draft", nullable=False),
        sa.Column("signed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_discharge_summaries_status", "discharge_summaries", ["status"])


def downgrade() -> None:
    op.drop_index("ix_discharge_summaries_status", table_name="discharge_summaries")
    op.drop_table("discharge_summaries")
    op.drop_index("ix_discharge_workflows_gate_pass_no", table_name="discharge_workflows")
    op.drop_index("ix_discharge_workflows_state", table_name="discharge_workflows")
    op.drop_table("discharge_workflows")
