"""Idempotency ledger for sweep-driven Aria-on-WhatsApp outbound reminders (Phase 5).

One row records that the outbound sweep
(``app.services.whatsapp_outbound_sweep_service``) has already handled a given
``(use_case, entity_id)`` pair — a past-due invoice, a refill-due medication,
or a ready pharmacy fulfilment. Its **existence** is the sweep's "already
done" signal (a row is claimed before/at send time and never re-processed),
exactly the role :class:`WhatsAppNoShowCheck` plays for the no-show cycle,
generalised across the three reminder use cases.

``status`` records the outcome (``sent`` / ``skipped``) for observability —
``skipped`` covers a patient with no contactable number or an explicit
opt-out — but the row is written either way so the entity is never re-scanned.

Portable types only (``sa.Uuid``/``sa.String``), so the SQLite test schema
built from ``Base.metadata.create_all`` matches Postgres.
"""

from __future__ import annotations

import uuid

from sqlalchemy import String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class WhatsAppOutboundDispatch(Base, TimestampMixin):
    __tablename__ = "whatsapp_outbound_dispatches"
    __table_args__ = (
        # Exactly one dispatch per (use case, entity) — the idempotency key.
        UniqueConstraint(
            "use_case", "entity_id", name="uq_whatsapp_outbound_dispatch_use_case_entity"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # "billing_reminder" | "refill_reminder" | "pharmacy_ready" — the
    # whatsapp_outbound_service.EVENT_* constant the send was routed through.
    use_case: Mapped[str] = mapped_column(String(40), nullable=False)
    # The domain row the reminder is about: invoice / medication / fulfilment
    # id. Not a typed FK because it spans three different tables.
    entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=False
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=False, index=True
    )
    # Outcome of the attempt: "sent" or "skipped" (no number / opted out).
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Redacted at write time is not needed — this column is never logged; it
    # stores the full wa_id for traceability of an actual send (null on skip).
    wa_id: Mapped[str | None] = mapped_column(String(24), nullable=True)
