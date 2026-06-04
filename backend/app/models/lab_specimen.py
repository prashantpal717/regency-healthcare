"""Lab specimen + worklist models — barcode chain-of-custody and routing.

``LabSpecimen``
    One physical sample drawn for a lab order. Carries the barcode and the
    accession number — the two identifiers that make the sample traceable
    end-to-end (the NABL chain-of-custody requirement). A specimen can be
    rejected (haemolysed / insufficient / mislabelled …), which routes the
    order item back for recollection.

``LabWorklist``
    A department (and optionally analyzer) work queue — the lab's analog
    of the pharmacy priority lanes. Received specimens are routed to the
    worklist for their test's department; the dashboard renders one
    column per active worklist.

The barcode + accession number are deliberately separate: the barcode is
printed on the tube at collection (it can be re-labelled on rejection),
while the accession number is assigned once at accessioning and never
changes — it is the durable lab identifier on the released report.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin

from app.models.test_catalog import TestDepartment  # re-used for routing


class SpecimenStatus(str, enum.Enum):
    ordered = "ordered"      # awaiting collection
    collected = "collected"  # drawn + barcoded
    received = "received"    # accessioned into the lab
    rejected = "rejected"    # failed acceptance — needs recollection


class SpecimenRejectionReason(str, enum.Enum):
    haemolysed = "haemolysed"
    insufficient = "insufficient"
    clotted = "clotted"
    mislabelled = "mislabelled"
    contaminated = "contaminated"
    expired = "expired"
    leaked = "leaked"


class LabSpecimen(Base, TimestampMixin):
    """One physical sample for a lab order."""

    __tablename__ = "lab_specimens"
    __table_args__ = (
        UniqueConstraint("barcode", name="uq_lab_specimens_barcode"),
        UniqueConstraint("accession_number", name="uq_lab_specimens_accession"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("lab_orders.id"),
        nullable=False,
        index=True,
    )
    # Printed on the tube at collection. Unique; scanned everywhere.
    barcode: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Durable lab identifier assigned at accessioning (e.g. "LAB-20260603-0042").
    # Null until the specimen is received.
    accession_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    container_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    collection_site: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    collected_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    collected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    received_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    status: Mapped[SpecimenStatus] = mapped_column(
        SAEnum(SpecimenStatus, name="specimenstatus", native_enum=False),
        nullable=False,
        default=SpecimenStatus.ordered,
        index=True,
    )
    rejection_reason: Mapped[Optional[SpecimenRejectionReason]] = mapped_column(
        SAEnum(SpecimenRejectionReason, name="specimenrejectionreason", native_enum=False),
        nullable=True,
    )


class LabWorklist(Base, TimestampMixin):
    """A department / analyzer work queue at a hospital lab."""

    __tablename__ = "lab_worklists"
    __table_args__ = (
        UniqueConstraint(
            "hospital_id", "department", "analyzer_name",
            name="uq_lab_worklists_hospital_dept_analyzer",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )
    department: Mapped[TestDepartment] = mapped_column(
        SAEnum(TestDepartment, name="testdepartment", native_enum=False),
        nullable=False,
        index=True,
    )
    # Optional analyzer this worklist feeds (L2 HL7/ASTM driver target).
    analyzer_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    label_en: Mapped[str] = mapped_column(String(80), nullable=False)
    label_hi: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
