"""Locum / contract clinician models (HR programme P3.S4 — healthcare moat).

The temporary-clinician engagement lifecycle. A locum is an
:class:`~app.models.employee.Employee` with ``employment_type = locum`` (or
``contract``); this module adds the *engagement* — the time-boxed, rate-bearing
arrangement under which they work — and the *sessions* worked, which drive
per-session pay.

The moat integration: an engagement cannot be **activated** until the locum
holds a current verified credentialing record (P3.S1) — temporary clinicians
are credential-checked exactly like permanent staff (NABH). The gate is
enforced in :mod:`app.services.locum_service`.

Money is stored in **integer paise** (consistent with the billing + payroll
programmes). Portable SQLAlchemy 2 types only.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Department, Employee


class LocumStatus(str, enum.Enum):
    """Lifecycle of a locum engagement.

    ``proposed`` → drafted. ``credentialing`` → awaiting credential
    verification. ``active`` → cleared and rosterable. ``completed`` →
    engagement ended. ``cancelled`` → terminated before/instead of completion.
    """

    proposed = "proposed"
    credentialing = "credentialing"
    active = "active"
    completed = "completed"
    cancelled = "cancelled"


class RateBasis(str, enum.Enum):
    """How the agreed rate is applied to logged sessions."""

    per_shift = "per_shift"
    per_hour = "per_hour"
    per_day = "per_day"
    fixed = "fixed"      # one flat fee for the whole engagement


class LocumEngagement(Base, TimestampMixin):
    """A time-boxed, rate-bearing engagement of a temporary clinician."""

    __tablename__ = "locum_engagements"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    agency: Mapped[str | None] = mapped_column(String(160), nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rate_basis: Mapped[RateBasis] = mapped_column(
        SAEnum(RateBasis, name="ratebasis", native_enum=False),
        default=RateBasis.per_shift,
        nullable=False,
    )
    rate_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[LocumStatus] = mapped_column(
        SAEnum(LocumStatus, name="locumstatus", native_enum=False),
        default=LocumStatus.proposed,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
    department: Mapped[Department | None] = relationship("Department", lazy="noload")


class LocumSession(Base, TimestampMixin):
    """One worked session under an engagement — drives per-session pay."""

    __tablename__ = "locum_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    engagement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("locum_engagements.id"),
        nullable=False,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # Units of the rate basis worked (hours / shifts / days). Ignored for a
    # ``fixed`` engagement (the flat fee is booked once).
    units: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    engagement: Mapped[LocumEngagement] = relationship("LocumEngagement", lazy="noload")
