"""Relax mobile + add unique index on email so staff can sign in by email.

Revision ID: 0004_staff_login_columns
Revises: 0003_user_password_hash
Create Date: 2026-05-20 12:00:00.000000

Why
---
Staff (doctors, admin, pharmacist, nurse) sign in with an email-style
username — e.g. ``ramesh.kumar@regencyhealth.co.in`` — and a password.
Patients still sign in by mobile + password + OTP.

This migration:

1. **Makes `users.mobile` nullable** so staff rows don't have to carry a
   placeholder phone number. The patient flow still demands a mobile at
   registration; only the column constraint is relaxed.
2. **Adds a unique index on `users.email`** so the staff-login endpoint
   can look users up by email cheaply and prevent duplicates.

SQLite has no `ALTER COLUMN`; the nullability change uses
``batch_alter_table`` so Alembic rebuilds the table behind the scenes.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0004_staff_login_columns"
down_revision: Union[str, None] = "0003_user_password_hash"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("mobile", existing_type=sa.String(length=15), nullable=True)
    op.create_index("ix_users_email", "users", ["email"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_email", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.alter_column("mobile", existing_type=sa.String(length=15), nullable=False)
