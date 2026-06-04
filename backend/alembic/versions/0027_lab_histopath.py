"""Lab L3-E — histopathology / cytology cases.

Revision ID: 0027_lab_histopath
Revises: 0026_lab_outreach
Create Date: 2026-06-04 14:00:00.000000

Adds ``histopath_cases`` — the narrative anatomic-pathology workflow
(specimen + clinical history → gross → microscopy → diagnosis → sign-out).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0027_lab_histopath"
down_revision: Union[str, None] = "0026_lab_outreach"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "histopath_cases",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("order_id", _UUID, sa.ForeignKey("lab_orders.id"), nullable=True),
        sa.Column("accession_number", sa.String(40), nullable=True),
        sa.Column("specimen_type", sa.String(160), nullable=False),
        sa.Column("clinical_history", sa.Text(), nullable=True),
        sa.Column("gross_description", sa.Text(), nullable=True),
        sa.Column("microscopic_description", sa.Text(), nullable=True),
        sa.Column("diagnosis", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="received", nullable=False),
        sa.Column("pathologist_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_histopath_cases_patient_id", "histopath_cases", ["patient_id"])
    op.create_index("ix_histopath_cases_status", "histopath_cases", ["status"])


def downgrade() -> None:
    op.drop_table("histopath_cases")
