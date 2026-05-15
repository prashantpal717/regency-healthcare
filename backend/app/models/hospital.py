"""Hospital model — physical facility within the Regency network.

Stores both English and Hindi variants of name and address for i18n.
``slug`` is the URL-safe identifier used in public routes.

Bed counts (``total_beds``, ``icu_beds``) feed into the operations
dashboard occupancy calculations.  ``nabh_accredited`` is rendered as a
trust badge on the public hospital card.

Relationships connect to doctors based at the hospital plus the
operations-layer models (``OperationsMetric``, ``DepartmentLoad``,
``AIAlert``) that power the admin dashboard.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.doctor import Doctor
    from app.models.operations_metric import OperationsMetric, DepartmentLoad, AIAlert


class Hospital(Base, TimestampMixin):
    __tablename__ = "hospitals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name_en: Mapped[str] = mapped_column(String, nullable=False)
    name_hi: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    city: Mapped[str] = mapped_column(String, nullable=False)
    address_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    address_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    phone: Mapped[str] = mapped_column(String, nullable=False)
    emergency_phone: Mapped[str] = mapped_column(String, nullable=False)
    lat: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    lng: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    total_beds: Mapped[int] = mapped_column(Integer, nullable=False)
    icu_beds: Mapped[int] = mapped_column(Integer, nullable=False)
    nabh_accredited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    established_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    doctors: Mapped[list[Doctor]] = relationship(
        "Doctor", back_populates="hospital", lazy="noload"
    )
    operations_metrics: Mapped[list[OperationsMetric]] = relationship(
        "OperationsMetric", back_populates="hospital", lazy="noload"
    )
    department_loads: Mapped[list[DepartmentLoad]] = relationship(
        "DepartmentLoad", back_populates="hospital", lazy="noload"
    )
    ai_alerts: Mapped[list[AIAlert]] = relationship(
        "AIAlert", back_populates="hospital", lazy="noload"
    )
