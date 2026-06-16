"""On-call duty & CME/CPD models (HR programme P3.S3 — healthcare moat).

Two related moat extensions:

* :class:`OnCallAssignment` — the on-call / emergency-duty rota, distinct from
  the fixed shift roster (P3.S2). On-call is "available if needed" cover for a
  ward on a date, with a primary / backup / specialist role and a contact
  number.
* :class:`CmeRecord` — Continuing Medical Education / CPD credit capture,
  optionally tagged to the license type it counts toward, so CME totals can
  gate license-renewal eligibility (the NABH/NMC link).

Portable SQLAlchemy 2 types only (no Postgres dialect imports). CME credits
are stored as ``Float`` (credit points, not money).
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    Float,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin
from app.models.employee import LicenseType

if TYPE_CHECKING:
    from app.models.employee import Department, Employee


class OnCallRole(str, enum.Enum):
    """An on-call clinician's role for the day."""

    primary = "primary"        # first responder
    backup = "backup"          # second-line cover
    specialist = "specialist"  # specialty on-call (e.g. anaesthesia)


class CmeCategory(str, enum.Enum):
    """The kind of CME / CPD activity (drives credit weighting in practice)."""

    conference = "conference"
    workshop = "workshop"
    online = "online"
    publication = "publication"
    teaching = "teaching"
    other = "other"


class OnCallAssignment(Base, TimestampMixin):
    """One on-call slot: a clinician covering a ward on a date in a role."""

    __tablename__ = "on_call_assignments"
    __table_args__ = (
        UniqueConstraint("department_id", "date", "role", name="uq_oncall_dept_date_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("departments.id"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    role: Mapped[OnCallRole] = mapped_column(
        SAEnum(OnCallRole, name="oncallrole", native_enum=False),
        default=OnCallRole.primary,
        nullable=False,
    )
    contact_phone: Mapped[str | None] = mapped_column(String(15), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)

    department: Mapped[Department] = relationship("Department", lazy="noload")
    employee: Mapped[Employee] = relationship("Employee", lazy="noload")


class CmeRecord(Base, TimestampMixin):
    """A logged CME / CPD activity with its credit value.

    ``license_type`` (optional) tags which professional registration this
    activity counts toward, so renewal eligibility can be assessed per license.
    """

    __tablename__ = "cme_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[CmeCategory] = mapped_column(
        SAEnum(CmeCategory, name="cmecategory", native_enum=False),
        default=CmeCategory.other,
        nullable=False,
    )
    credits: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    activity_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    license_type: Mapped[LicenseType | None] = mapped_column(
        SAEnum(LicenseType, name="licensetype", native_enum=False), nullable=True
    )
    certificate_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
