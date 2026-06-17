"""Payroll anomaly model (HR programme — AI-assisted anomaly detection).

A :class:`PayrollAnomaly` is one suspicious finding raised against a
:class:`~app.models.payroll.Payslip` within a :class:`~app.models.payroll.PayrollRun`
— for example a net-pay swing versus the employee's previous month, a peer
outlier, a negative net, or missing statutory deductions.

Human-in-the-loop (root ``CLAUDE.md`` rule #2, "all HITL + audited")
--------------------------------------------------------------------
Findings are **automated/AI-assisted and never auto-actioned**. Each is created
``flagged`` and a payroll admin must explicitly **acknowledge** (confirmed —
needs follow-up) or **dismiss** (false positive) it. The detection is
statistical; an LLM adds an advisory run summary. The anomaly never mutates the
payslip — it only annotates the run for review. Every transition is audited.

Presentation-free: the row stores the ``anomaly_type`` + numeric ``detail``;
the frontend composes the localized explanation (i18n parity). Portable
SQLAlchemy 2 types only; money in integer paise.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    String,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.payroll import Payslip


class AnomalyType(str, enum.Enum):
    """What kind of payroll irregularity was detected."""

    net_pay_swing = "net_pay_swing"            # large change vs the prior month
    net_pay_outlier = "net_pay_outlier"        # statistical outlier vs run peers
    negative_net = "negative_net"              # net pay below zero
    missing_deductions = "missing_deductions"  # gross > 0 but no deductions
    high_deduction_ratio = "high_deduction_ratio"  # deductions dominate gross


class AnomalySeverity(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"


class AnomalyStatus(str, enum.Enum):
    """The HITL review state of an anomaly finding."""

    flagged = "flagged"            # awaiting human review
    acknowledged = "acknowledged"  # confirmed real — needs follow-up
    dismissed = "dismissed"        # reviewed as a false positive


class PayrollAnomaly(Base, TimestampMixin):
    """One flagged payroll anomaly awaiting (or carrying) a human decision."""

    __tablename__ = "payroll_anomalies"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    payroll_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("payroll_runs.id"),
        nullable=False,
        index=True,
    )
    payslip_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("payslips.id"), nullable=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    anomaly_type: Mapped[AnomalyType] = mapped_column(
        SAEnum(AnomalyType, name="anomalytype", native_enum=False), nullable=False
    )
    severity: Mapped[AnomalySeverity] = mapped_column(
        SAEnum(AnomalySeverity, name="anomalyseverity", native_enum=False), nullable=False
    )
    # Magnitude of the deviation (pct change, z-score or ratio) — for ranking.
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Numeric evidence the frontend localises into an explanation (paise, pct…).
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, server_default="{}", nullable=False)
    status: Mapped[AnomalyStatus] = mapped_column(
        SAEnum(AnomalyStatus, name="anomalystatus", native_enum=False),
        default=AnomalyStatus.flagged,
        nullable=False,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    payslip: Mapped[Payslip | None] = relationship("Payslip", lazy="noload")
