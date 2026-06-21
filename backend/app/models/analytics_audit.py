"""Append-only audit trail for the AI Analytics platform.

Every analytics question — answered, blocked, or no-data — writes exactly one
row here. This is the compliance record the build plan requires (Section 2 /
Phase 0 gap C-2): who asked, in what role and language, what SQL each domain
agent generated, which tables were touched, how many rows came back, and a
hash of the result — sufficient to reconstruct an event for DPDP breach
records and CERT-In's 6-hour reporting window.

Append-only by convention in M1 (no UPDATE/DELETE in code). Production phase
P3 hardens this into a hash-chained / WORM store. Distinct from the existing
``audit_logs`` table, which only covers ``/api/patients/*`` HTTP mutations and
captures neither queries nor results.

Portable types only (``sa.Uuid``, ``sa.JSON``, ``sa.String``, ``sa.Text``,
``sa.Integer``) so the same model works on SQLite (dev) and Postgres (prod).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AnalyticsAudit(Base):
    """One immutable row per analytics request. No UPDATE/DELETE in app code."""

    __tablename__ = "analytics_audit"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Actor ────────────────────────────────────────────────────────────
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=True
    )
    role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)

    # ── Request ──────────────────────────────────────────────────────────
    question: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # "fast" | "planner" | "blocked" — which orchestration path ran.
    route: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # "answered" | "blocked" | "no_data" — the outcome.
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    blocked_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)

    # ── Grounding evidence (populated from M2) ───────────────────────────
    domains: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)
    # domain → generated SQL string. Stored so every number is traceable.
    generated_sql: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}", nullable=False
    )
    tables_touched: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Hash of the result set — proves what was returned without storing PHI.
    result_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Certified semantic-layer provenance (M3): which reviewed metric(s) backed
    # the answer, and whether the answer came from certified SQL (vs. ad-hoc).
    metrics_used: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)
    certified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # ── Model provenance ─────────────────────────────────────────────────
    provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ── Correlation ──────────────────────────────────────────────────────
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=True
    )
