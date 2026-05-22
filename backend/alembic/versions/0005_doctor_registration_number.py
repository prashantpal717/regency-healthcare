"""Add registration_number column to doctors table.

Revision ID: 0005_doctor_registration_number
Revises: 0004_staff_login_columns
Create Date: 2026-05-22 12:00:00.000000

Why
---
Every practising doctor in India carries a 5-digit registration number
issued by their state medical council. We surface it on doctor profile
cards, prescription letterheads and admin lookups, so it lives as a
first-class column on the `doctors` table with a unique index.

Nullable on this revision so the migration itself never fails; the
``scripts/import_doctors_csv.py`` backfill populates every row in the
same transaction that loads the real doctor roster.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0005_doctor_registration_number"
down_revision: Union[str, None] = "0004_staff_login_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # VARCHAR(5) chosen because state medical council registration numbers
    # are typically 4–6 digits — we standardise on 5 across this dataset.
    op.add_column(
        "doctors",
        sa.Column("registration_number", sa.String(length=5), nullable=True),
    )
    op.create_index(
        "ix_doctors_registration_number",
        "doctors",
        ["registration_number"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_doctors_registration_number", table_name="doctors")
    op.drop_column("doctors", "registration_number")
