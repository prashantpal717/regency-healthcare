"""Link invoices to appointments (M19.10 Front Desk billing).

Reception collects the consultation fee against a specific appointment.
``invoices.appointment_id`` is a nullable FK — null for legacy/encounter
invoices created outside the desk. The link lets the billing board show
paid/unpaid per appointment and makes fee collection idempotent.

Revision ID: 0015_invoice_appointment
Revises:     0014_appointment_checkin
Create Date: 2026-06-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_invoice_appointment"
down_revision = "0014_appointment_checkin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("invoices", schema=None) as batch:
        batch.add_column(
            sa.Column("appointment_id", sa.Uuid(as_uuid=True, native_uuid=True), nullable=True)
        )
        batch.create_index("ix_invoices_appointment_id", ["appointment_id"])
        batch.create_foreign_key(
            "fk_invoices_appointment_id", "appointments", ["appointment_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("invoices", schema=None) as batch:
        batch.drop_constraint("fk_invoices_appointment_id", type_="foreignkey")
        batch.drop_index("ix_invoices_appointment_id")
        batch.drop_column("appointment_id")
