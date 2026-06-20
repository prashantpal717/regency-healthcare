"""Blood Bank portal (Phase 3b) — donation camps (blood drives).

Adds the ``blood_camps`` table and a nullable ``camp_id`` FK on
``blood_donations`` so a collection can be attributed to a camp.

All types are portable SQLAlchemy generics (SQLite-safe). Enums are stored as
VARCHAR (``native_enum=False``) so new values need no migration. ``camp_id`` is
added as a nullable column (no batch alter needed — plain ``add_column``).

Rollback:
    ``downgrade()`` drops ``blood_donations.camp_id`` then the ``blood_camps``
    table. Data is not preserved.

Revision ID: 0040_blood_camps
Revises: 0039_blood_bank_transfusion
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0040_blood_camps"
down_revision = "0039_blood_bank_transfusion"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "blood_camps",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("camp_code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("location", sa.String(255), nullable=True),
        sa.Column("organizer", sa.String(160), nullable=True),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("target_units", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(12), server_default="planned", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_camps_camp_code", "blood_camps", ["camp_code"], unique=True)
    op.create_index("ix_blood_camps_hospital_id", "blood_camps", ["hospital_id"])
    op.create_index("ix_blood_camps_scheduled_date", "blood_camps", ["scheduled_date"])
    op.create_index("ix_blood_camps_status", "blood_camps", ["status"])

    # batch_alter_table → plain ALTER on Postgres, copy-and-move on SQLite
    # (SQLite cannot ALTER-add a column carrying a FOREIGN KEY otherwise).
    with op.batch_alter_table("blood_donations") as batch:
        batch.add_column(
            sa.Column("camp_id", _UUID, sa.ForeignKey("blood_camps.id"), nullable=True)
        )
    op.create_index("ix_blood_donations_camp_id", "blood_donations", ["camp_id"])


def downgrade() -> None:
    op.drop_index("ix_blood_donations_camp_id", table_name="blood_donations")
    with op.batch_alter_table("blood_donations") as batch:
        batch.drop_column("camp_id")
    op.drop_table("blood_camps")
