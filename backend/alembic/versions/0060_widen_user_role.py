"""Widen users.role so longer role values stop truncating.

Revision ID: 0060_widen_user_role
Revises: 0059_inventory_forecasts
Create Date: 2026-06-20 07:00:00.000000

Why
---
``users.role`` was created as ``VARCHAR(20)`` in the very first migration
(0001) and never widened as the ``UserRole`` enum grew. ``blood_bank_technician``
is 21 characters, so seeding (or creating) a user with that role fails with
``StringDataRightTruncationError``. Widen to 32 to give headroom for future
role names without another migration.

SQLite has no ``ALTER COLUMN``; the length change uses ``batch_alter_table``
so Alembic rebuilds the table behind the scenes.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0060_widen_user_role"
down_revision: Union[str, None] = "0059_inventory_forecasts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("role", existing_type=sa.String(length=20), type_=sa.String(length=32))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("role", existing_type=sa.String(length=32), type_=sa.String(length=20))
