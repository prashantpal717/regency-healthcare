"""Vitals — add temperature_c + notes columns.

Nurse-portal Phase 1. The bedside vitals form captures body temperature and a
free-text observation note; the existing ``vitals`` table had neither. Both
columns are nullable (additive, zero-backfill) so existing readings are
unaffected. Temperature is stored in Celsius (canonical) — the nurse UI
captures °F and converts on write.

All types are portable SQLAlchemy generics (SQLite-safe).

Rollback:
    ``downgrade()`` drops both columns. Recorded temperatures/notes are lost.

Revision ID: 0034_vitals_temperature_notes
Revises: 0033_ipd_wards_beds_admissions
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0034_vitals_temperature_notes"
down_revision = "0033_ipd_wards_beds_admissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vitals", sa.Column("temperature_c", sa.Numeric(4, 1), nullable=True))
    op.add_column("vitals", sa.Column("notes", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("vitals", "notes")
    op.drop_column("vitals", "temperature_c")
