"""Recruitment / ATS models (HR programme — first AI feature).

A focused slice of the Applicant Tracking System centred on **AI resume
parsing under a human-in-the-loop gate**:

* :class:`JobRequisition` — an approved opening to recruit for, scoped to a
  hospital branch and (optionally) a department / designation.
* :class:`Candidate` — one applicant against a requisition. Their pasted
  ``resume_text`` is parsed by the LLM into structured fields. Critically, the
  AI output lands in :attr:`Candidate.ai_draft` (status ``pending``) and is
  **never** written to the canonical :attr:`Candidate.parsed_data` until an HR
  user explicitly accepts it — root ``CLAUDE.md`` rule #2 (no auto-save of LLM
  output). Every transition is audited (DPDP / rule #4).

Portable SQLAlchemy 2 types only (no Postgres dialect imports) so the SQLite
test path keeps working.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Department, Designation
    from app.models.hospital import Hospital


class RequisitionStatus(str, enum.Enum):
    """Lifecycle of a hiring requisition."""

    open = "open"            # actively recruiting
    on_hold = "on_hold"      # paused
    closed = "closed"        # filled or cancelled


class CandidateStatus(str, enum.Enum):
    """Where a candidate sits in the hiring pipeline."""

    applied = "applied"
    screening = "screening"
    shortlisted = "shortlisted"
    interview = "interview"
    offer = "offer"
    hired = "hired"
    rejected = "rejected"


class ParseStatus(str, enum.Enum):
    """State of the AI resume-parse draft (the HITL accept/reject gate).

    ``none`` → not parsed yet. ``pending`` → AI draft awaiting human review
    (NOT applied to the canonical record). ``accepted`` → reviewer applied the
    draft. ``rejected`` → reviewer discarded it.
    """

    none = "none"
    pending = "pending"
    accepted = "accepted"
    rejected = "rejected"


class JobRequisition(Base, TimestampMixin):
    """An approved opening to recruit for, scoped to a hospital branch."""

    __tablename__ = "job_requisitions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    designation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("designations.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Free-form employment type label (full_time / locum / …) — kept as a
    # string so a requisition isn't coupled to the payroll enum.
    employment_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    openings: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[RequisitionStatus] = mapped_column(
        SAEnum(RequisitionStatus, name="requisitionstatus", native_enum=False),
        default=RequisitionStatus.open,
        nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    hospital: Mapped[Hospital] = relationship("Hospital", lazy="noload")
    department: Mapped[Department | None] = relationship("Department", lazy="noload")
    designation: Mapped[Designation | None] = relationship("Designation", lazy="noload")


class Candidate(Base, TimestampMixin):
    """One applicant against a requisition, with the AI-parse HITL gate.

    ``ai_draft`` holds the unreviewed LLM extraction (status ``pending``);
    ``parsed_data`` holds the structured fields only **after** a human accepts
    the draft. The two are deliberately separate so AI output is never trusted
    until reviewed.
    """

    __tablename__ = "candidates"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requisition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("job_requisitions.id"),
        nullable=False,
        index=True,
    )
    # Canonical identity (HR-entered at intake; the parser may backfill blanks).
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)  # referral / portal / …
    resume_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[CandidateStatus] = mapped_column(
        SAEnum(CandidateStatus, name="candidatestatus", native_enum=False),
        default=CandidateStatus.applied,
        nullable=False,
    )

    # ── AI resume-parse HITL gate ───────────────────────────────────────
    # Unreviewed LLM output. NEVER applied to ``parsed_data`` automatically.
    ai_draft: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai_draft_status: Mapped[ParseStatus] = mapped_column(
        SAEnum(ParseStatus, name="parsestatus", native_enum=False),
        default=ParseStatus.none,
        nullable=False,
    )
    # Structured fields a human has reviewed and accepted (the trusted copy).
    parsed_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requisition: Mapped[JobRequisition] = relationship("JobRequisition", lazy="noload")
