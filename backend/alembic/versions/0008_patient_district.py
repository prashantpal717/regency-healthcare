"""Add `district` column to patients table.

Revision ID: 0008_patient_district
Revises: 0007_patient_address_and_consents
Create Date: 2026-05-24 23:45:00.000000

Why
---
The registration wizard now presents State + District as cascading
dropdowns (UX requirement — patients shouldn't have to type district
names with inconsistent spellings). District is a meaningful axis for
facility routing within Uttar Pradesh (Regency's primary catchment),
so it gets its own column rather than being folded into ``address_line2``.

Nullable on this revision; older rows + non-UP patients (who continue
to use free-text districts in the UI for now) read as NULL.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0008_patient_district"
down_revision: Union[str, None] = "0007_patient_address_and_consents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "patients",
        sa.Column("district", sa.String(length=100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("patients", "district")
