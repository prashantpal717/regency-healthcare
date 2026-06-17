"""HR programme — Recruitment / ATS (first AI feature: resume parsing).

Adds the hiring requisition (``job_requisitions``) and the candidate pipeline
(``candidates``). A candidate's pasted resume is parsed by the LLM into
``ai_draft`` (status ``pending``) and only copied into the trusted
``parsed_data`` once a human accepts it — the HITL gate (root CLAUDE.md rule
#2). Portable SQLAlchemy 2 types only. See
``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0045_recruitment"
down_revision: str | None = "0044_locum"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "job_requisitions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("designation_id", _UUID, sa.ForeignKey("designations.id"), nullable=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("employment_type", sa.String(20), nullable=True),
        sa.Column("openings", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_job_requisitions_hospital_id", "job_requisitions", ["hospital_id"])

    op.create_table(
        "candidates",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("requisition_id", _UUID, sa.ForeignKey("job_requisitions.id"), nullable=False),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(160), nullable=True),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("source", sa.String(40), nullable=True),
        sa.Column("resume_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="applied", nullable=False),
        sa.Column("ai_draft", sa.JSON(), nullable=True),
        sa.Column("ai_draft_status", sa.String(12), server_default="none", nullable=False),
        sa.Column("parsed_data", sa.JSON(), nullable=True),
        sa.Column("parsed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_candidates_requisition_id", "candidates", ["requisition_id"])


def downgrade() -> None:
    op.drop_index("ix_candidates_requisition_id", table_name="candidates")
    op.drop_table("candidates")
    op.drop_index("ix_job_requisitions_hospital_id", table_name="job_requisitions")
    op.drop_table("job_requisitions")
