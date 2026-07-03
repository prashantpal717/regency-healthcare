"""Extend admissions with admission-desk fields (IPD portal G1).

Adds the columns the Front Desk/IPD admission wizard and discharge desk
need that the Phase-0 nurse-portal `admissions` table never carried:

    - ``admission_no``          — unique-per-hospital slip number
                                   (``RGY-IPD-YY-NNNNN``), assigned by
                                   ``ipd_service._next_admission_no``.
    - ``admission_type``        — emergency / planned / transfer_in.
    - ``admission_source``      — opd / er / referral / direct.
    - ``payer_mode``            — self_pay / insurance / tpa_cashless /
                                   corporate / government.
    - ``expected_discharge_at`` — EDD, captured at admission (command-centre
                                   "discharges today/tomorrow" queues).
    - ``attendant``              — JSON (name/relation/phone only — DPDP-
                                   minimised next-of-kin contact).
    - ``discharge_type``        — routine / lama / transferred / expired.
    - ``discharge_notes``       — free text (LAMA counselling record etc.).

All columns are nullable: existing Phase-0 rows and the nurse portal's
direct-admit flow keep working unchanged (backward-compatible payload per
docs/ipd-portal-design.md §3.4); the admit-wizard orchestration
(``ipd_admission_service``) is what always populates them going forward.

The unique constraint uses ``batch_alter_table`` — SQLite has no
``ALTER TABLE ADD CONSTRAINT``; Alembic rebuilds the table behind the
scenes in batch mode (same convention as 0004/0010).

Revision ID: 0069_admission_desk_fields
Revises: 0068_whatsapp_outbound_queue
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0069_admission_desk_fields"
down_revision: str | None = "0068_whatsapp_outbound_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("admissions", sa.Column("admission_no", sa.String(30), nullable=True))
    op.add_column("admissions", sa.Column("admission_type", sa.String(20), nullable=True))
    op.add_column("admissions", sa.Column("admission_source", sa.String(20), nullable=True))
    op.add_column("admissions", sa.Column("payer_mode", sa.String(20), nullable=True))
    op.add_column(
        "admissions",
        sa.Column("expected_discharge_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("admissions", sa.Column("attendant", sa.JSON(), nullable=True))
    op.add_column("admissions", sa.Column("discharge_type", sa.String(20), nullable=True))
    op.add_column("admissions", sa.Column("discharge_notes", sa.Text(), nullable=True))

    op.create_index("ix_admissions_admission_no", "admissions", ["admission_no"])
    with op.batch_alter_table("admissions") as batch:
        batch.create_unique_constraint(
            "uq_admissions_hospital_no", ["hospital_id", "admission_no"]
        )


def downgrade() -> None:
    with op.batch_alter_table("admissions") as batch:
        batch.drop_constraint("uq_admissions_hospital_no", type_="unique")
    op.drop_index("ix_admissions_admission_no", table_name="admissions")
    op.drop_column("admissions", "discharge_notes")
    op.drop_column("admissions", "discharge_type")
    op.drop_column("admissions", "attendant")
    op.drop_column("admissions", "expected_discharge_at")
    op.drop_column("admissions", "payer_mode")
    op.drop_column("admissions", "admission_source")
    op.drop_column("admissions", "admission_type")
    op.drop_column("admissions", "admission_no")
