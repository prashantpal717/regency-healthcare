"""Grievance ticket model — patient complaints and feedback.

Tickets are submitted via the public grievance form (no login required)
and managed in the admin grievance portal.  ``patient_id`` is nullable
because the submitter may not be a registered patient.

Status lifecycle::

    open → in_progress → resolved → closed

``assigned_to`` links to a staff ``User`` row for the admin handling the
ticket.  ``resolved_at`` is set when status transitions to ``resolved``.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.user import User


class GrievanceStatus(str, enum.Enum):
    open = "open"
    in_progress = "in_progress"
    resolved = "resolved"
    closed = "closed"


class GrievanceTicket(Base, TimestampMixin):
    __tablename__ = "grievance_tickets"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=True
    )
    submitter_name: Mapped[str] = mapped_column(String, nullable=False)
    submitter_email: Mapped[str] = mapped_column(String, nullable=False)
    subject: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[GrievanceStatus] = mapped_column(
        SAEnum(GrievanceStatus, name="grievancestatus", native_enum=False),
        server_default="open",
        nullable=False,
    )
    assigned_to: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    patient: Mapped[Optional[Patient]] = relationship(
        "Patient", foreign_keys=[patient_id], lazy="noload"
    )
    assignee: Mapped[Optional[User]] = relationship(
        "User", foreign_keys=[assigned_to], lazy="noload"
    )
