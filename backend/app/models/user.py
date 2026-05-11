"""Authentication identity model.

A :class:`User` represents *who can log in* — distinct from clinical
identity (:class:`app.models.patient.Patient`) or staff identity
(:class:`app.models.doctor.Doctor`). Every login session is tied to a
single User row; the role determines which application surface they reach
post-auth (patient portal, doctor portal, admin console, etc.).

Lifecycle
---------
1. **First OTP sign-in (patient)** → :func:`auth_service._get_or_create_user`
   inserts a User (role=patient) and a matching Patient row in one txn.
2. **Staff users** are seeded by ``backend/seed.py`` or created out-of-band
   (no public sign-up flow for staff).
3. **Deactivation** sets ``is_active=False`` rather than deleting — protects
   audit trails and foreign-key history.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor


class UserRole(str, enum.Enum):
    """Application role enum — drives JWT claims and route guards.

    Values are lowercase strings for parity with the JWT ``role`` claim.
    """

    patient = "patient"
    doctor = "doctor"
    admin = "admin"
    nurse = "nurse"


class User(Base, TimestampMixin):
    """One row per identity that can authenticate against the platform.

    Attributes:
        id: UUID primary key (Python-side default).
        mobile: 10-digit Indian mobile number, unique. Used as the OTP target.
        role: One of :class:`UserRole` — controls which portal the user
            lands on after login.
        is_active: Soft-disable flag. Inactive users can't sign in but
            their FKs (audit logs, notes) remain intact.
        last_login_at: Stamped on every successful OTP verify. Useful for
            session-staleness UI and dormant-account reports.

    Relationships:
        patient: Optional 1:1 → :class:`Patient`. Populated for role=patient.
        doctor:  Optional 1:1 → :class:`Doctor`.  Populated for role=doctor.

        Both are ``lazy="noload"`` — load explicitly with ``selectinload``
        when you actually need them, otherwise pay nothing.
    """

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    mobile: Mapped[str] = mapped_column(String(15), unique=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="userrole", native_enum=False), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    patient: Mapped[Optional[Patient]] = relationship(
        "Patient", back_populates="user", uselist=False, lazy="noload"
    )
    doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", back_populates="user", uselist=False, lazy="noload"
    )
