"""Lab / medical report model.

A report is an investigation result (blood work, imaging, pathology)
linked to a patient and optionally to the appointment that ordered it.
``findings`` stores structured key-value results as JSON (portable
across PostgreSQL and SQLite), while ``summary_en`` / ``summary_hi``
hold human-readable prose.

Status lifecycle::

    pending → ready → reviewed

``ordering_doctor`` FK is nullable because some reports (e.g. external
lab uploads) may not have an in-system doctor.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Date, Enum as SAEnum, ForeignKey, JSON, String, Text, Uuid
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
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("appointments.id"), nullable=True
    )
    report_type: Mapped[str] = mapped_column(String, nullable=False)
    ordered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    report_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        SAEnum(ReportStatus, name="reportstatus", native_enum=False), nullable=False
    )
    findings: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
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
