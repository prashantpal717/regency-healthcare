"""Operations dashboard data models.

Three tables power the hospital operations portal:

``OperationsMetric``
    KPI cards — bed occupancy, surgeries, ER visits, etc. One row per
    (hospital, metric_type) pair, unique-constrained.  A background task
    (``app/tasks/metrics_jitter.py``) periodically jitters values to
    simulate real-time fluctuation in dev/demo.

``DepartmentLoad``
    Per-department patient load as a percentage, rendered as horizontal
    bars on the dashboard.

``AIAlert``
    Auto-generated or admin-created operational alerts (e.g. "ER
    overcrowded — divert ambulances").  Has a lifecycle:
    ``is_active=True`` → ``resolved_at`` set → ``is_active=False``.

Shared enums ``TrendDirection`` and ``AlertLevel`` are used across the
three models and re-exported from ``models/__init__.py``.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.hospital import Hospital


class TrendDirection(str, enum.Enum):
    up = "up"
    down = "down"
    stable = "stable"


class AlertLevel(str, enum.Enum):
    ok = "ok"
    warn = "warn"
    critical = "critical"


class OperationsMetric(Base, TimestampMixin):
    __tablename__ = "operations_metrics"
    __table_args__ = (
        UniqueConstraint("hospital_id", "metric_type", name="uq_operations_metrics_hospital_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    metric_type: Mapped[str] = mapped_column(String, nullable=False, index=True)
    value_current: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    value_total: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    trend_direction: Mapped[TrendDirection] = mapped_column(
        SAEnum(TrendDirection, name="trenddirection", native_enum=False),
        server_default="stable",
        nullable=False,
    )
    trend_value: Mapped[Decimal] = mapped_column(Numeric, server_default="0", nullable=False)
    ai_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    alert_level: Mapped[AlertLevel] = mapped_column(
        SAEnum(AlertLevel, name="alertlevel", native_enum=False),
        server_default="ok",
        nullable=False,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    hospital: Mapped[Hospital] = relationship(
        "Hospital", back_populates="operations_metrics", lazy="noload"
    )


class DepartmentLoad(Base, TimestampMixin):
    __tablename__ = "department_loads"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    department_name: Mapped[str] = mapped_column(String, nullable=False)
    load_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    current_patients: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    average_wait_minutes: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    hospital: Mapped[Hospital] = relationship(
        "Hospital", back_populates="department_loads", lazy="noload"
    )


class AIAlert(Base, TimestampMixin):
    __tablename__ = "ai_alerts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    alert_level: Mapped[AlertLevel] = mapped_column(
        SAEnum(AlertLevel, name="alertlevel", native_enum=False, create_constraint=False),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    action_required: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    hospital: Mapped[Hospital] = relationship(
        "Hospital", back_populates="ai_alerts", lazy="noload"
    )
