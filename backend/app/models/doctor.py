from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.specialty import Specialty
    from app.models.hospital import Hospital
    from app.models.slot import Slot
    from app.models.appointment import Appointment
    from app.models.medication import Medication
    from app.models.record import HealthRecord
    from app.models.soap_note import SOAPNote


class Doctor(Base, TimestampMixin):
    __tablename__ = "doctors"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    specialty_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("specialties.id"), nullable=False, index=True
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String, nullable=False)
    qualification: Mapped[str] = mapped_column(String, nullable=False)
    experience_years: Mapped[int] = mapped_column(Integer, nullable=False)
    bio_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bio_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    photo_initials: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    consultation_fee_inr: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    available_days: Mapped[list[Any]] = mapped_column(
        JSONB, server_default="[]", nullable=False
    )
    languages: Mapped[list[Any]] = mapped_column(
        JSONB, server_default='["English","Hindi"]', nullable=False
    )
    rating: Mapped[Decimal] = mapped_column(
        Numeric(2, 1), server_default="4.5", nullable=False
    )
    total_reviews: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user: Mapped[Optional[User]] = relationship(
        "User", back_populates="doctor", lazy="noload"
    )
    specialty: Mapped[Specialty] = relationship(
        "Specialty", back_populates="doctors", lazy="noload"
    )
    hospital: Mapped[Hospital] = relationship(
        "Hospital", back_populates="doctors", lazy="noload"
    )
    slots: Mapped[list[Slot]] = relationship(
        "Slot", back_populates="doctor", lazy="noload"
    )
    appointments: Mapped[list[Appointment]] = relationship(
        "Appointment", back_populates="doctor", lazy="noload"
    )
