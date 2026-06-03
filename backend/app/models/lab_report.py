"""Lab report models — structured lab results with AI summaries.

A :class:`LabReport` groups individual :class:`LabResultItem` rows for a
single test panel (e.g. CBC, Lipid Profile).  Each result item carries a
LOINC code, reference range, and computed status (normal / low / high /
critical).

The :class:`LabReportSummary` stores a rule-based plain-English (and Hindi)
explanation generated at report release time.  No external API is called
in Phase 1 — summaries come from a local rule engine that maps LOINC codes
+ status to pre-written explanation text.

Status lifecycle::

    processing → results_entered → released → viewed

On release, a notification is emitted to the patient.  If any result item
is CRITICAL, an immediate SMS alert fires to both patient and doctor.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor
    from app.models.encounter import Encounter


class LabReportStatus(str, enum.Enum):
    processing = "processing"
    results_entered = "results_entered"
    released = "released"
    viewed = "viewed"


class LabResultStatus(str, enum.Enum):
    normal = "normal"
    low = "low"
    high = "high"
    critical = "critical"


class LabReport(Base, TimestampMixin):
    __tablename__ = "lab_reports"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True
    )
    ordered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    panel_name: Mapped[str] = mapped_column(String, nullable=False)
    panel_name_hi: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    status: Mapped[LabReportStatus] = mapped_column(
        SAEnum(LabReportStatus, name="labreportstatus", native_enum=False), nullable=False
    )
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    released_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    has_critical: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # ── Lab-portal linkage (added with the Lab portal, migration 0021) ──
    # Links a released report back to the order it came from. Nullable so
    # the existing seeded/legacy reports (which predate the order pipeline)
    # remain valid; the patient-read contract above is unchanged.
    lab_order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_orders.id"), nullable=True
    )
    # The specific ordered test/panel this report resulted (migration 0022).
    # One report per order item; lets validation advance the exact item.
    lab_order_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_order_items.id"), nullable=True
    )
    # Durable lab identifier copied from the accessioned specimen.
    accession_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # Pathologist who signed out the report (HITL sign-out).
    validated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    validated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Collection→release turnaround in seconds, computed on release.
    tat_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # True when the report was released by the autoverification rules engine
    # without a human touch (L2). Abnormal/critical never autoverify.
    autoverified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # True when the LangGraph LLM node enriched the summary; False means the
    # deterministic rule-based summary shipped (the model is never required).
    ai_enriched: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Amendment trail — a released report can be corrected by a pathologist.
    amended: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    amendment_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    amended_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    amended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    result_items: Mapped[list[LabResultItem]] = relationship(
        "LabResultItem", back_populates="lab_report", lazy="noload"
    )
    summary: Mapped[Optional[LabReportSummary]] = relationship(
        "LabReportSummary", back_populates="lab_report", uselist=False, lazy="noload"
    )

    patient: Mapped[Patient] = relationship("Patient", lazy="noload")
    ordering_doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", foreign_keys=[ordered_by], lazy="noload"
    )


class LabResultItem(Base, TimestampMixin):
    __tablename__ = "lab_result_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    lab_report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_reports.id"), nullable=False, index=True
    )
    loinc_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    test_name_en: Mapped[str] = mapped_column(String, nullable=False)
    test_name_hi: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(30), nullable=False)
    reference_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_max: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[LabResultStatus] = mapped_column(
        SAEnum(LabResultStatus, name="labresultstatus", native_enum=False), nullable=False
    )
    method: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    lab_report: Mapped[LabReport] = relationship(
        "LabReport", back_populates="result_items", lazy="noload"
    )


class LabReportSummary(Base, TimestampMixin):
    __tablename__ = "lab_report_summaries"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    lab_report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_reports.id"), nullable=False, unique=True
    )
    summary_en: Mapped[str] = mapped_column(Text, nullable=False)
    summary_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    lab_report: Mapped[LabReport] = relationship(
        "LabReport", back_populates="summary", lazy="noload"
    )
