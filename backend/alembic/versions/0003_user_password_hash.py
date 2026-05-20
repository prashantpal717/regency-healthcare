"""Add password_hash + email columns to users table.

Revision ID: 0003_user_password_hash
Revises: 0002_patient_lifecycle
Create Date: 2026-05-20 00:00:00.000000

Why
---
Patient login is moving from "OTP-only" to a two-step "password + OTP" flow,
and we now want patients to self-register from the portal. Both flows need
to store a bcrypt password hash and the patient's e-mail on the auth row.

The columns are nullable so existing seeded staff users (which authenticate
via the demo username/password handler in mocks/handlers/doctor.ts) are
unaffected. The seed script re-hashes "1234" for every patient row on each
reseed.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0003_user_password_hash"
down_revision: Union[str, None] = "0002_patient_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("password_hash", sa.String(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("email", sa.String(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "email")
    op.drop_column("users", "password_hash")
