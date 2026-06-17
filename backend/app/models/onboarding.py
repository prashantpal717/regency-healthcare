"""Onboarding models (HR programme Phase 2).

The pre-join → joined journey for a new hire:

* :class:`OnboardingCase` — one new hire's onboarding, moving
  ``invited → in_progress → completed`` (or ``withdrawn``). On completion the
  case is converted into an :class:`~app.models.employee.Employee` and
  ``employee_id`` is linked back.
* :class:`OnboardingTask` — a checklist item (document upload, form, IT setup,
  orientation). Document tasks carry a ``document_name`` **label only** — never
  the statutory PII value (root ``CLAUDE.md`` rule #3 / DPDP). Each task is
  human-verified: ``pending → submitted → verified`` (or ``rejected``).

Portable SQLAlchemy 2 types only; every mutation is audited by the service.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin
from app.models.employee import EmploymentType

if TYPE_CHECKING:
    from app.models.employee import Employee


class OnboardingStatus(str, enum.Enum):
    """Lifecycle of an onboarding case."""

    invited = "invited"          # case created, checklist not started
    in_progress = "in_progress"  # documents being collected / verified
    completed = "completed"      # converted to an Employee
    withdrawn = "withdrawn"      # candidate dropped out


class TaskCategory(str, enum.Enum):
    document = "document"
    form = "form"
    it_setup = "it_setup"
    orientation = "orientation"


class TaskAssignee(str, enum.Enum):
    candidate = "candidate"
    hr = "hr"


class TaskStatus(str, enum.Enum):
    pending = "pending"        # not yet submitted
    submitted = "submitted"    # submitted, awaiting HR verification
    verified = "verified"      # HR approved (HITL)
    rejected = "rejected"      # HR rejected — candidate must resubmit


class OnboardingCase(Base, TimestampMixin):
    """One new hire's onboarding case."""

    __tablename__ = "onboarding_cases"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(15), nullable=True)
    designation_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    join_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    employment_type: Mapped[EmploymentType] = mapped_column(
        SAEnum(EmploymentType, name="employmenttype", native_enum=False),
        default=EmploymentType.full_time,
        nullable=False,
    )
    status: Mapped[OnboardingStatus] = mapped_column(
        SAEnum(OnboardingStatus, name="onboardingstatus", native_enum=False),
        default=OnboardingStatus.invited,
        nullable=False,
    )
    assigned_hr_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    # Traceability back to a hired application (no hard FK to keep modules decoupled).
    source_application_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=True
    )
    # Set once the case is converted into an employee record.
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    tasks: Mapped[list[OnboardingTask]] = relationship(
        "OnboardingTask", back_populates="case", lazy="noload"
    )
    employee: Mapped[Employee | None] = relationship(
        "Employee", foreign_keys=[employee_id], lazy="noload"
    )


class OnboardingTask(Base, TimestampMixin):
    """A checklist item within an onboarding case."""

    __tablename__ = "onboarding_tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("onboarding_cases.id"),
        nullable=False, index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[TaskCategory] = mapped_column(
        SAEnum(TaskCategory, name="taskcategory", native_enum=False),
        default=TaskCategory.document,
        nullable=False,
    )
    is_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    assignee: Mapped[TaskAssignee] = mapped_column(
        SAEnum(TaskAssignee, name="taskassignee", native_enum=False),
        default=TaskAssignee.candidate,
        nullable=False,
    )
    status: Mapped[TaskStatus] = mapped_column(
        SAEnum(TaskStatus, name="taskstatus", native_enum=False),
        default=TaskStatus.pending,
        nullable=False,
    )
    # Label only (e.g. "aadhaar_card.pdf") — never the PII value itself.
    document_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    case: Mapped[OnboardingCase] = relationship(
        "OnboardingCase", back_populates="tasks", lazy="noload"
    )
