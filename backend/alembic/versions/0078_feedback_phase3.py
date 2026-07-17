"""feedback_phase3 — service graph, recognitions, pulse-cycle bookkeeping.

Phase 3 of the feedback ecosystem (``docs/feedback-ecosystem-design.md``):

- ``service_relationships`` — directed provider→consumer department edges
  carrying the cross-department scorecard template + cadence; the cycle
  sweep issues from these.
- ``employee_recognitions`` — identified peer "high-five" feed.
- ``feedback_trigger_rules.last_fired_at`` — cycle bookkeeping for
  ``pulse_cycle`` rules (event-driven rules leave it NULL).

Portable types only; enums stay VARCHAR.

Revision ID: 0078_feedback_phase3
Revises: 0077_feedback_foundation

Rollback:
    ``downgrade()`` drops both tables and the column. Data is not
    preserved on downgrade.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0078_feedback_phase3"
down_revision: str | None = "0077_feedback_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "service_relationships",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "provider_department_id", _UUID, sa.ForeignKey("departments.id"), nullable=False
        ),
        sa.Column(
            "consumer_department_id", _UUID, sa.ForeignKey("departments.id"), nullable=False
        ),
        sa.Column("template_id", _UUID, sa.ForeignKey("survey_templates.id"), nullable=False),
        sa.Column("cadence_days", sa.Integer(), server_default="30", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "provider_department_id",
            "consumer_department_id",
            name="uq_service_relationships_edge",
        ),
    )
    op.create_index(
        "ix_service_relationships_provider_department_id",
        "service_relationships",
        ["provider_department_id"],
    )
    op.create_index(
        "ix_service_relationships_consumer_department_id",
        "service_relationships",
        ["consumer_department_id"],
    )

    op.create_table(
        "employee_recognitions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("from_employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("to_employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("message", sa.String(280), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_employee_recognitions_from_employee_id", "employee_recognitions", ["from_employee_id"]
    )
    op.create_index(
        "ix_employee_recognitions_to_employee_id", "employee_recognitions", ["to_employee_id"]
    )

    op.add_column(
        "feedback_trigger_rules",
        sa.Column("last_fired_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("feedback_trigger_rules", "last_fired_at")
    op.drop_index(
        "ix_employee_recognitions_to_employee_id", table_name="employee_recognitions"
    )
    op.drop_index(
        "ix_employee_recognitions_from_employee_id", table_name="employee_recognitions"
    )
    op.drop_table("employee_recognitions")
    op.drop_index(
        "ix_service_relationships_consumer_department_id", table_name="service_relationships"
    )
    op.drop_index(
        "ix_service_relationships_provider_department_id", table_name="service_relationships"
    )
    op.drop_table("service_relationships")
