"""Lab L3-A — quality-control tables (materials + runs).

Revision ID: 0024_lab_qc
Revises: 0023_lab_analyzer
Create Date: 2026-06-04 11:00:00.000000

Adds ``qc_materials`` (control products with target mean/SD per analyte +
level) and ``qc_runs`` (each measurement + z-score + Westgard outcome) —
the Levey-Jennings / multirule QC foundation a NABL lab needs.

Portable types; enum stored as VARCHAR (native_enum=False).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0024_lab_qc"
down_revision: Union[str, None] = "0023_lab_analyzer"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "qc_materials",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("test_id", _UUID, sa.ForeignKey("test_catalog.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("lot_number", sa.String(40), nullable=True),
        sa.Column("target_mean", sa.Float(), nullable=False),
        sa.Column("target_sd", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(30), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_qc_materials_test_id", "qc_materials", ["test_id"])

    op.create_table(
        "qc_runs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("material_id", _UUID, sa.ForeignKey("qc_materials.id"), nullable=False),
        sa.Column("measured_value", sa.Float(), nullable=False),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("status", sa.String(20), server_default="pass", nullable=False),
        sa.Column("westgard_flags", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("run_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("run_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_qc_runs_material_id", "qc_runs", ["material_id"])
    op.create_index("ix_qc_runs_run_at", "qc_runs", ["run_at"])


def downgrade() -> None:
    op.drop_table("qc_runs")
    op.drop_table("qc_materials")
