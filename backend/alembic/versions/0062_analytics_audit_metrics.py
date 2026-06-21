"""Add semantic-layer provenance columns to analytics_audit (M3).

Revision ID: 0062_analytics_audit_metrics
Revises: 0061_analytics_audit
Create Date: 2026-06-21 11:00:00.000000

Why
---
Milestone M3 introduces the certified semantic layer. The audit trail now
records which certified metric(s) backed each answer and whether the answer
came from certified SQL (vs. ad-hoc LLM SQL), so provenance is reconstructable
per question.

Changes:
    - Adds ``metrics_used`` (JSON, default ``[]``) and ``certified`` (Boolean,
      nullable) to ``analytics_audit``. Portable types only.

Rollback:
    ``downgrade()`` drops both columns.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0062_analytics_audit_metrics"
down_revision: str | None = "0061_analytics_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("analytics_audit") as batch:
        batch.add_column(
            sa.Column("metrics_used", sa.JSON(), server_default="[]", nullable=False)
        )
        batch.add_column(sa.Column("certified", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("analytics_audit") as batch:
        batch.drop_column("certified")
        batch.drop_column("metrics_used")
