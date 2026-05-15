"""Patient consent tracking model.

HIPAA-style consent management: each row records that a patient granted
consent for a specific ``purpose`` (e.g. ``medical_care``,
``data_sharing``) at a point in time.  Consent can later be withdrawn by
setting ``withdrawn_at`` and flipping ``is_active`` to False.

The ``ConsentMiddleware`` checks for an active ``medical_care`` consent
before allowing access to ``/api/patients/*`` endpoints.

``ip_address`` is stored as ``String(45)`` (not INET) so the column
works on both PostgreSQL and SQLite.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient


class Consent(Base, TimestampMixin):
    __tablename__ = "consents"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    purpose: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[str] = mapped_column(String, nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    withdrawn_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Store IP as string (INET is PostgreSQL-specific)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    # Managed at application level: True when withdrawn_at IS NULL
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="consents", lazy="noload"
    )
