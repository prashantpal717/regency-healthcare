"""Clinical rostering models (HR programme P3.S2 — healthcare moat).

The skill-mix safety layer on top of the S2 roster (``shift_assignments``,
now carrying a ``department_id``). A :class:`StaffingRequirement` is the
policy for one ward × shift: the minimum head-count, the minimum nurses /
doctors, and optionally a clinical privilege the ward *requires* someone on
duty to hold (e.g. an ICU night shift needs a clinician with the ICU-admission
privilege). The service evaluates a ward's roster against these rules and
flags understaffed / unsafe shifts.

This is the integration no generic HRMS has: the roster is checked against
the P3.S1 credentialing/privileging data, not just head-counts.

Portable SQLAlchemy 2 types only (no Postgres dialect imports).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.attendance import Shift
    from app.models.credentialing import ClinicalPrivilege
    from app.models.employee import Department


class StaffingRequirement(Base, TimestampMixin):
    """Skill-mix policy for one department × shift.

    ``min_total`` / ``min_nurses`` / ``min_doctors`` are head-count floors;
    ``required_privilege_id`` (optional) names a clinical privilege at least
    one rostered clinician must hold for the shift to be considered *safe*.
    """

    __tablename__ = "staffing_requirements"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("departments.id"),
        nullable=False,
        index=True,
    )
    shift_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("shifts.id"),
        nullable=False,
        index=True,
    )
    min_total: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    min_nurses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    min_doctors: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    required_privilege_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("clinical_privileges.id"),
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    department: Mapped[Department] = relationship("Department", lazy="noload")
    shift: Mapped[Shift] = relationship("Shift", lazy="noload")
    required_privilege: Mapped[ClinicalPrivilege | None] = relationship(
        "ClinicalPrivilege", lazy="noload"
    )
