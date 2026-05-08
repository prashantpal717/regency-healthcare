from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.appointment import Appointment
    from app.models.doctor import Doctor


class GeneratedBy(str, enum.Enum):
    ai = "ai"
    doctor = "doctor"


class SOAPStatus(str, enum.Enum):
    draft = "draft"
    pending_review = "pending_review"
    approved = "approved"
    rejected = "rejected"


class SOAPNote(Base, TimestampMixin):
    __tablename__ = "soap_notes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=False, index=True
    )
    generated_by: Mapped[GeneratedBy] = mapped_column(
        SAEnum(GeneratedBy, name="generatedbytype"), nullable=False
    )
    subjective: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    objective: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assessment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    plan: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[SOAPStatus] = mapped_column(
        SAEnum(SOAPStatus, name="soapstatus"),
        server_default="draft",
        nullable=False,
    )
    doctor_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=True
    )

    appointment: Mapped[Appointment] = relationship(
        "Appointment", back_populates="soap_notes", lazy="noload"
    )
    approving_doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", foreign_keys=[approved_by], lazy="noload"
    )
