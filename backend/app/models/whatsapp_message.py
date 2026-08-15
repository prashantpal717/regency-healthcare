"""Aria-on-WhatsApp message log — the Meta Cloud API channel adapter's spine.

Phase 1 (webhook foundation): every inbound/outbound WhatsApp message is
logged here, keyed by Meta's own ``wa_id`` (the contact's WhatsApp-formatted
phone number) and ``meta_message_id`` (delivery-status correlation +
webhook-retry idempotency). There is deliberately no ``patient_id`` FK yet —
Phase 2 ("Identity linking") adds a separate ``whatsapp_links`` table mapping
a ``wa_id`` to a ``Patient`` once the contact is matched/verified. Until then
this table is a pure channel transport log, not a clinical record.

Why ``wa_id`` is stored in plain text (unlike the Aria-Voice
``caller_hash``/``caller_msisdn_masked`` pattern in ``voice_call.py``): it is
a load-bearing identifier — every future outbound send (reminders,
confirmations, AI replies) addresses the Cloud API by this exact value, the
same way ``User.mobile`` is stored in plain text because OTP login depends on
it. Masking it here would break the channel. DPDP minimisation is instead
enforced by (a) never logging the raw value to structlog/console (see
``whatsapp_service``), and (b) explicit ``audit_logs`` rows on every mutation
— ``AuditMiddleware`` only auto-covers ``/api/patients/*``, so ``/api/
whatsapp/*`` writes its own audit trail.

Portable types only (``sa.Uuid``, ``sa.JSON``, ``sa.String``, ``sa.Text``) so
SQLite (dev/tests) and Postgres (prod) both work. Enum *values* are validated
at the Pydantic-schema layer; the columns themselves are plain ``String`` so
adding a new status/type never needs a migration.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


# ── Enums (stored as VARCHAR; values validated in app/schemas/whatsapp.py) ──


class WhatsAppDirection(str, enum.Enum):
    inbound = "inbound"
    outbound = "outbound"


class WhatsAppMessageType(str, enum.Enum):
    """Meta message ``type`` field, plus ``template`` for our own sends."""

    text = "text"
    interactive = "interactive"
    button = "button"
    template = "template"
    image = "image"
    document = "document"
    audio = "audio"
    location = "location"
    unknown = "unknown"


class WhatsAppMessageStatus(str, enum.Enum):
    """Outbound delivery lifecycle, updated by Meta's ``statuses`` webhook.

    Inbound messages are written directly as ``received`` — there is no
    delivery handshake for messages Meta delivers to us.
    """

    queued = "queued"
    sent = "sent"
    delivered = "delivered"
    read = "read"
    failed = "failed"
    received = "received"


# ── Table ────────────────────────────────────────────────────────────────────


class WhatsAppMessage(Base, TimestampMixin):
    """One inbound or outbound WhatsApp message — the channel transport log.

    Idempotency:
        ``meta_message_id`` is unique once set (nullable, since an outbound
        send can fail before Meta ever assigns one). The webhook router
        additionally short-circuits on this id via a Redis dedupe key
        *before* a row is even attempted (see
        :func:`app.services.whatsapp_service.claim_message_id`) — the DB
        unique index is the second line of defence, not the first.
    """

    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        # Both already existed in migration 0064 / 0082 but were never declared
        # on the model, so `alembic check` reported them as drift and an
        # --autogenerate run would have proposed dropping them.
        Index("ix_whatsapp_messages_created_at", "created_at"),
        # Backs the analytics stitcher's per-contact scan and the dashboard's
        # thread ordering.
        Index("ix_whatsapp_messages_wa_id_created_at", "wa_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # ── Identity (Phase 2 adds patient linkage via whatsapp_links) ───────
    wa_id: Mapped[str] = mapped_column(String(24), nullable=False, index=True)

    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    message_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)

    # Meta's own message id (``wamid....``) — present once Meta accepts it.
    meta_message_id: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, unique=True, index=True
    )
    # Set on outbound template sends so failures are traceable to a template
    # name without re-parsing raw_payload.
    template_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    body_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Full Meta webhook entry / Graph API response, for replay + debugging.
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}", nullable=False
    )
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── Phase 7 (analytics) — assigned asynchronously, never on the hot path ──
    #
    # Both are nullable by design. The Meta webhook writes this row
    # synchronously before its 200 ack; the analytics stitcher assigns these
    # seconds later from a background task. Making either NOT NULL would drag
    # conversation resolution into the webhook request, which is exactly the
    # latency the Phase 7 design exists to avoid — and would require a
    # backfill of all historical rows before the migration could even apply.
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # 1-based position within the conversation, for stable transcript ordering
    # when two messages share a timestamp.
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
