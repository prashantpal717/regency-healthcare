"""WhatsApp ``wa_id`` ⇄ ``Patient`` identity links (Aria-on-WhatsApp Phase 2).

A ``wa_id`` (Meta's WhatsApp-formatted contact number) is resolved to one or
more ``Patient`` rows via the *same* multi-patient-per-phone roster
``booking_identity.roster()`` already serves for online booking — not the
separate ``CaregiverRelationship`` system (see
``app.services.whatsapp_identity_service`` module docstring for why).

One row per ``(wa_id, patient_id)`` pair, written once and never updated —
a link is either present (this contact has been resolved to that patient at
least once) or absent. ``created_at`` (from :class:`TimestampMixin`) is the
link timestamp the implementation plan calls for; there is no separate
column for it.

Like ``WhatsAppMessage.wa_id``, the number is stored in plain text (it is
the address future outbound sends use), with DPDP minimisation enforced by
never logging the raw value and by the explicit ``audit_logs`` rows the
identity service writes on every link/consent mutation.
"""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class WhatsAppLinkMethod(str, enum.Enum):
    """How a ``wa_id``↔patient link was established."""

    auto_verified_phone = "auto_verified_phone"
    disambiguation_reply = "disambiguation_reply"


class WhatsAppLink(Base, TimestampMixin):
    """One resolved ``wa_id`` → ``Patient`` mapping."""

    __tablename__ = "whatsapp_links"
    __table_args__ = (
        UniqueConstraint("wa_id", "patient_id", name="uq_whatsapp_links_wa_id_patient_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    wa_id: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    link_method: Mapped[str] = mapped_column(String(30), nullable=False)
