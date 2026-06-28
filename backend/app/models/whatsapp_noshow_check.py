"""No-show prevention check tracking (Aria-on-WhatsApp Phase 3 — the core ask).

One row per appointment that has entered the T-2h no-show check window. The
table is both the *idempotency key* ``tasks/whatsapp_reminders.py`` uses to
decide whether an appointment has already been sent/nudged/escalated (an
absent row means "not yet checked"), and the record of how the patient's
decision — if any — was reached, for the QA visibility the implementation
plan calls for on the rule-based free-text classifier.

Status lifecycle (advanced only by ``tasks.whatsapp_reminders`` and
``services.whatsapp_noshow_service``, never skipped backwards)::

    sent -> nudged -> escalated      (no/unclear reply — Front Desk takes over)
    sent | nudged | escalated -> confirmed   (clear "yes", whenever it arrives)
    sent | nudged | escalated -> declined    (clear "no", whenever it arrives)

``confirmed`` and ``declined`` are the only terminal states. Escalating to
Front Desk is a hand-off, not a dead end — a clear reply that arrives after
escalation still resolves the check; see
:func:`app.services.whatsapp_noshow_service.handle_inbound_reply`.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class WhatsAppNoShowStatus(str, enum.Enum):
    sent = "sent"
    nudged = "nudged"
    confirmed = "confirmed"
    declined = "declined"
    escalated = "escalated"


class WhatsAppNoShowCheck(Base, TimestampMixin):
    """Tracks one appointment's T-2h / T-30m / T-15m no-show reminder cycle."""

    __tablename__ = "whatsapp_noshow_checks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # One check per appointment — the scheduler's idempotency key.
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("appointments.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Denormalised from the WhatsAppLink at send time so a reply can be routed
    # back to the right check even if the link table changes later.
    wa_id: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    status: Mapped[WhatsAppNoShowStatus] = mapped_column(
        SAEnum(WhatsAppNoShowStatus, name="whatsappnoshowstatus", native_enum=False),
        nullable=False,
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    nudged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    escalated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # "button" | "free_text" — which channel produced the confirm/decline,
    # kept for QA on the rule-based classifier's real-world accuracy.
    decision_source: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
