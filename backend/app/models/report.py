from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Date, Enum as SAEnum, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.appointment import Appointment
    from app.models.doctor import Doctor


class ReportStatus(str, enum.Enum):
    pending = "pending"
    ready = "ready"
    reviewed = "reviewed"


class Report(Base, TimestampMixin):
    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=True
    )
    report_type: Mapped[str] = mapped_column(String, nullable=False)
    ordered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    report_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        SAEnum(ReportStatus, name="reportstatus"), nullable=False
    )
    findings: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    summary_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="reports", lazy="noload"
    )
    appointment: Mapped[Optional[Appointment]] = relationship(
        "Appointment", back_populates="reports", lazy="noload"
    )
    ordering_doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", foreign_keys=[ordered_by], lazy="noload"
    )
