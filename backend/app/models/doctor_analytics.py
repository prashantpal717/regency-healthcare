"""Doctor analytics model — rolling consultation-time average (M19.9 P2A).

One row per doctor. Feeds the OPD predictive-ETA engine: a waiting
token's estimated visit time is derived from ``tokens_ahead ×
avg_consultation_minutes``.

The average is a **rolling window** over the doctor's last N completed
consultations (window size in ``settings.ETA_ROLLING_WINDOW``, default 50).
Recomputed by the analytics worker (P2E) on every ``queue/complete``.

Cold start: a brand-new doctor has ``avg_consultation_minutes = 10.0`` and
``sample_size = 0``. Until ``sample_size >= 5`` the ETA engine uses the
10-minute default rather than the (noisy) early average.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.doctor import Doctor


class DoctorAnalytics(Base, TimestampMixin):
    """Per-doctor rolling-average consultation time for ETA prediction."""

    __tablename__ = "doctor_analytics"

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), primary_key=True
    )
    # Numeric(5,2) → up to 999.99 minutes; default 10.00 (cold start).
    avg_consultation_minutes: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("10.00")
    )
    # Number of completed consultations counted into the current average.
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_recomputed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    doctor: Mapped[Doctor] = relationship("Doctor", lazy="noload")
