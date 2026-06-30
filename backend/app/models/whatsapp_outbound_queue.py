"""Durable outbound send queue for Aria-on-WhatsApp (Phase 6 — background dispatcher).

Decouples the Meta Graph send from the request that triggered it. When a
notification fans out to WhatsApp, ``notification_service.create_notification``
enqueues one row here (instant, DB-only) instead of awaiting the HTTP call — so
a slow Meta response never adds latency to a lab-staff report release or a
patient booking. A background worker
(``whatsapp_dispatch_service.process_queue``) drains the queue and sends with
retry + backoff.

Status lifecycle::

    pending  → sent     (Meta accepted it)
             → skipped  (terminal no-send: no number / opted out / unmapped)
             → dead     (transient failures exhausted ``max_attempts``)

A ``pending`` row is eligible once ``next_attempt_at <= now``; a transient
failure bumps ``attempts``, records ``last_error``, and pushes
``next_attempt_at`` out by an exponential backoff rather than failing
permanently.

Portable types only (``sa.Uuid`` / ``sa.String`` / ``sa.JSON``), so the SQLite
test schema built from ``Base.metadata.create_all`` matches Postgres.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class WhatsAppOutboundQueue(Base, TimestampMixin):
    __tablename__ = "whatsapp_outbound_queue"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # The target patient — the worker re-resolves the wa_id at send time (a
    # link may have changed since enqueue), so only the patient is stored.
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=False, index=True
    )
    # Registry key (whatsapp_outbound_service.EVENT_* / a NotificationEventType
    # value) the worker routes through to pick the template + builder.
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    action_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    # The notification metadata the template builder consumes (amount label,
    # doctor/when/hospital, …). No clinical free text is ever placed here.
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}", nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # When the row next becomes eligible for a send attempt (now at enqueue;
    # pushed out by backoff after a transient failure).
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
