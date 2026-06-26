"""Add Aria-Voice telephony tables (call logs, transcripts, analytics, health).

Revision ID: 0063_voice_calls
Revises: 0062_analytics_audit_metrics
Create Date: 2026-06-26 12:00:00.000000

Why
---
The standalone voicebot (``voice/`` at the repo root) had no persistence — no
call logs, transcripts, or analytics. The Command Centre dashboard and the
post-call analytics pipeline need that data in the shared database. This
migration adds the four tables the Aria-Voice agent reports into:

    - ``voice_calls``           — one row per inbound call leg (spine).
    - ``voice_call_turns``      — transcript + per-turn latency metrics.
    - ``voice_call_analytics``  — one post-call intelligence row per call.
    - ``voice_agent_health``    — periodic agent/infra health snapshots.

DPDP Act 2023: no raw caller MSISDN is stored — only a masked display form
and a salted hash (see ``app/models/voice_call.py``).

Changes:
    - Portable SQLAlchemy generics only (``sa.Uuid``, ``sa.JSON``, ``sa.String``,
      ``sa.Text``, ``sa.Integer``, ``sa.Float``, ``sa.Boolean``) so SQLite (dev)
      and Postgres (prod) both work.
    - Unique index on ``voice_calls.call_sid`` (idempotent ingest) and on
      ``voice_call_analytics.call_id`` (one analytics row per call); lookup
      indexes on status/started_at, the turn FK, and the health timestamp.

Rollback:
    ``downgrade()`` drops all four tables. Call data is not preserved.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0063_voice_calls"
down_revision: str | None = "0062_analytics_audit_metrics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "voice_calls",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("call_sid", sa.String(64), nullable=False),
        sa.Column("stream_sid", sa.String(64), nullable=True),
        sa.Column("exotel_account_sid", sa.String(64), nullable=True),
        sa.Column("caller_msisdn_masked", sa.String(24), nullable=True),
        sa.Column("caller_hash", sa.String(64), nullable=True),
        sa.Column("direction", sa.String(12), server_default="inbound", nullable=False),
        sa.Column("language", sa.String(16), nullable=True),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("outcome", sa.String(16), nullable=True),
        sa.Column("department", sa.String(64), nullable=True),
        sa.Column("hospital", sa.String(64), nullable=True),
        sa.Column("turn_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("escalated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("escalation_reason", sa.String(120), nullable=True),
        sa.Column(
            "consent_captured", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("consent_policy_version", sa.String(20), nullable=True),
        sa.Column("consent_captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "started_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index("ix_voice_calls_call_sid", "voice_calls", ["call_sid"], unique=True)
    op.create_index("ix_voice_calls_status", "voice_calls", ["status"])
    op.create_index("ix_voice_calls_started_at", "voice_calls", ["started_at"])
    op.create_index("ix_voice_calls_caller_hash", "voice_calls", ["caller_hash"])

    op.create_table(
        "voice_call_turns",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "call_id", _UUID,
            sa.ForeignKey(
                "voice_calls.id",
                ondelete="CASCADE",
                name="fk_voice_call_turns_call_id_voice_calls",
            ),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("language", sa.String(16), nullable=True),
        sa.Column("stt_confidence", sa.Float(), nullable=True),
        sa.Column("llm_ttft_ms", sa.Integer(), nullable=True),
        sa.Column("tts_ttfb_ms", sa.Integer(), nullable=True),
        sa.Column("grounding_source", sa.String(16), nullable=True),
        sa.Column(
            "at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index("ix_voice_call_turns_call_id", "voice_call_turns", ["call_id"])

    op.create_table(
        "voice_call_analytics",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "call_id", _UUID,
            sa.ForeignKey(
                "voice_calls.id",
                ondelete="CASCADE",
                name="fk_voice_call_analytics_call_id_voice_calls",
            ),
            nullable=False,
        ),
        sa.Column("intent", sa.String(60), nullable=True),
        sa.Column("intent_confidence", sa.Float(), nullable=True),
        sa.Column("sentiment", sa.String(16), nullable=True),
        sa.Column("sentiment_score", sa.Float(), nullable=True),
        sa.Column("resolution", sa.String(16), nullable=True),
        sa.Column("entities", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("flags", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("unresolved_query", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(20), nullable=True),
        sa.Column("model_used", sa.String(80), nullable=True),
        sa.Column("processing_status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_voice_call_analytics_call_id", "voice_call_analytics", ["call_id"], unique=True
    )

    op.create_table(
        "voice_agent_health",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "ts", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("sarvam_stt_latency_ms", sa.Integer(), nullable=True),
        sa.Column("sarvam_llm_ttft_ms", sa.Integer(), nullable=True),
        sa.Column("sarvam_tts_ttfb_ms", sa.Integer(), nullable=True),
        sa.Column("sarvam_error_rate", sa.Float(), nullable=True),
        sa.Column("sarvam_status", sa.String(16), nullable=True),
        sa.Column("exotel_webhook_ok", sa.Boolean(), nullable=True),
        sa.Column("active_calls", sa.Integer(), nullable=True),
        sa.Column("uptime_seconds", sa.Integer(), nullable=True),
        sa.Column("rss_mb", sa.Float(), nullable=True),
        sa.Column("tunnel_url", sa.String(200), nullable=True),
        sa.Column("source", sa.String(20), server_default="voicebot", nullable=False),
    )
    op.create_index("ix_voice_agent_health_ts", "voice_agent_health", ["ts"])


def downgrade() -> None:
    op.drop_index("ix_voice_agent_health_ts", table_name="voice_agent_health")
    op.drop_table("voice_agent_health")
    op.drop_index("ix_voice_call_analytics_call_id", table_name="voice_call_analytics")
    op.drop_table("voice_call_analytics")
    op.drop_index("ix_voice_call_turns_call_id", table_name="voice_call_turns")
    op.drop_table("voice_call_turns")
    op.drop_index("ix_voice_calls_caller_hash", table_name="voice_calls")
    op.drop_index("ix_voice_calls_started_at", table_name="voice_calls")
    op.drop_index("ix_voice_calls_status", table_name="voice_calls")
    op.drop_index("ix_voice_calls_call_sid", table_name="voice_calls")
    op.drop_table("voice_calls")
