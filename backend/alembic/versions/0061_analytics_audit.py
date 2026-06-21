"""Add analytics_audit table (AI Analytics platform, milestone M1).

Revision ID: 0061_analytics_audit
Revises: 0060_widen_user_role
Create Date: 2026-06-21 09:00:00.000000

Why
---
The AI Analytics platform needs a query-level audit trail the existing
``audit_logs`` table cannot provide: it must capture, per leadership question,
the role, language, generated SQL per domain, tables touched, result row count,
and a result hash (build plan Section 2 / Phase 0 gap C-2). This migration
adds the dedicated, append-only ``analytics_audit`` table.

Append-only by app convention in M1 (no UPDATE/DELETE in code). Production
phase P3 hardens it into a hash-chained / WORM store.

Changes:
    - Adds ``analytics_audit`` table. Portable SQLAlchemy generics only
      (``sa.Uuid``, ``sa.JSON``, ``sa.String``, ``sa.Text``, ``sa.Integer``)
      so SQLite (dev) and Postgres (prod) both work.
    - Indexes on ``user_id`` and ``timestamp`` for audit lookups.

Rollback:
    ``downgrade()`` drops the table. Audit data is not preserved on downgrade.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0061_analytics_audit"
down_revision: str | None = "0060_widen_user_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "analytics_audit",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "timestamp", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("user_id", _UUID, nullable=True),
        sa.Column("role", sa.String(40), nullable=True),
        sa.Column("language", sa.String(8), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(40), nullable=True),
        sa.Column("route", sa.String(20), nullable=True),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("blocked_reason", sa.String(80), nullable=True),
        sa.Column("domains", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("generated_sql", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("tables_touched", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("result_hash", sa.String(64), nullable=True),
        sa.Column("provider", sa.String(20), nullable=True),
        sa.Column("model", sa.String(80), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("request_id", _UUID, nullable=True),
    )
    op.create_index("ix_analytics_audit_user_id", "analytics_audit", ["user_id"])
    op.create_index("ix_analytics_audit_timestamp", "analytics_audit", ["timestamp"])


def downgrade() -> None:
    op.drop_index("ix_analytics_audit_timestamp", table_name="analytics_audit")
    op.drop_index("ix_analytics_audit_user_id", table_name="analytics_audit")
    op.drop_table("analytics_audit")
