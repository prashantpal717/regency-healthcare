"""Convert invoice/payment money columns from float rupees to integer paise.

Epic E1 of the Billing & Payments programme. Establishes the money
invariant: every monetary value is stored as integer paise (1 rupee =
100 paise), never a float.

Affected columns
----------------
- ``invoices``           : subtotal, discount, tax, total, amount_paid
- ``invoice_line_items`` : unit_price, total
- ``payments``           : amount

Data migration: each value is multiplied by 100 and rounded to the
nearest paisa *before* the column type is narrowed to ``Integer`` so no
precision is lost (e.g. ₹78.75 → 7875 paise).

Revision ID: 0016_money_to_paise
Revises: 0015_invoice_appointment
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_money_to_paise"
down_revision = "0015_invoice_appointment"
branch_labels = None
depends_on = None


# (table, column) pairs to convert.
_MONEY_COLUMNS: list[tuple[str, str]] = [
    ("invoices", "subtotal"),
    ("invoices", "discount"),
    ("invoices", "tax"),
    ("invoices", "total"),
    ("invoices", "amount_paid"),
    ("invoice_line_items", "unit_price"),
    ("invoice_line_items", "total"),
    ("payments", "amount"),
]


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # 1. Scale existing float rupees → whole-paise values (still in the
    #    float column for now). ROUND exists on both SQLite and Postgres.
    for table, column in _MONEY_COLUMNS:
        op.execute(f"UPDATE {table} SET {column} = ROUND({column} * 100)")

    # 2. Narrow the column type to Integer. On SQLite this happens via the
    #    batch table-rebuild (render_as_batch); on Postgres we pass an
    #    explicit USING cast so the already-integral floats convert cleanly.
    for table, column in _MONEY_COLUMNS:
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column(
                column,
                existing_type=sa.Float(),
                type_=sa.Integer(),
                existing_nullable=False,
                postgresql_using=f"ROUND({column})::integer" if is_postgres else None,
            )


def downgrade() -> None:
    # Widen back to Float, then scale paise → rupees.
    for table, column in _MONEY_COLUMNS:
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column(
                column,
                existing_type=sa.Integer(),
                type_=sa.Float(),
                existing_nullable=False,
            )
    for table, column in _MONEY_COLUMNS:
        op.execute(f"UPDATE {table} SET {column} = {column} / 100.0")
