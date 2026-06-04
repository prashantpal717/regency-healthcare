"""Quality-control models — control materials + QC runs (L3-A).

NABL/CAP labs run *control materials* (products with a known target mean +
SD for each analyte and level) alongside patient samples, then chart the
measured values on a Levey-Jennings plot and apply Westgard multirules to
catch analytical drift before it reaches a patient report.

``QcMaterial``
    One control product for one analyte at one level (e.g. "Normal" /
    "Abnormal"), carrying the assayed target mean + SD + unit and lot/expiry.

``QcRun``
    A single measurement of a control material. Stores the value, the
    computed z-score, the Westgard outcome (pass/warning/fail + the rule
    codes that fired), and who ran it — the audit trail a NABL assessor
    expects.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class QcStatus(str, enum.Enum):
    pass_ = "pass"      # trailing underscore — ``pass`` is a keyword
    warning = "warning"
    fail = "fail"


class QcMaterial(Base, TimestampMixin):
    """A control product for one analyte at one level."""

    __tablename__ = "qc_materials"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    # The analyte this control checks (a component test in the catalogue).
    test_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("test_catalog.id"),
        nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False)  # e.g. "L1"/"Normal"
    lot_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    target_mean: Mapped[float] = mapped_column(Float, nullable=False)
    target_sd: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class QcRun(Base, TimestampMixin):
    """One measurement of a control material with its Westgard outcome."""

    __tablename__ = "qc_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    material_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("qc_materials.id"),
        nullable=False, index=True,
    )
    measured_value: Mapped[float] = mapped_column(Float, nullable=False)
    z_score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[QcStatus] = mapped_column(
        SAEnum(QcStatus, name="qcstatus", native_enum=False),
        nullable=False, default=QcStatus.pass_, index=True,
    )
    # List of Westgard rule codes that fired (e.g. ["1-2s"], ["1-3s","2-2s"]).
    westgard_flags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    run_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
