"""Add ai_summary column to patients table.

Revision ID: 0006_patient_ai_summary
Revises: 0005_doctor_registration_number
Create Date: 2026-05-24 18:00:00.000000

Why
---
The LangGraph health-insights pipeline (`app/ai/health_insights/`)
produces a personalised 80-110 word AI summary every time the patient
hits "Refresh insights" on the dashboard. Previously we only persisted
the numeric score + delta — the summary text was lost the moment the
component unmounted, which meant the dashboard always opened to an
empty placeholder until the patient re-clicked refresh.

This migration adds a nullable TEXT column so the latest summary lives
on the patient row and the dashboard can render it on first paint.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0006_patient_ai_summary"
down_revision: Union[str, None] = "0005_doctor_registration_number"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "patients",
        sa.Column("ai_summary", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("patients", "ai_summary")
