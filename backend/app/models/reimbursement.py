"""Reimbursement / expense-claim models (HR programme Phase 2).

Employees raise expense claims with line items; HR/finance approves (optionally
at a reduced amount) and marks them paid:

* :class:`ReimbursementClaim` — one claim, moving
  ``draft → submitted → approved → paid`` (or ``rejected``).
* :class:`ReimbursementItem` — an expense line. ``receipt_name`` is a filename
  **label only**, never the document content (root ``CLAUDE.md`` rule #3).

Money is stored as integer **paise** (repo convention — never float rupees).
Portable SQLAlchemy 2 types only; every mutation is audited by the service.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class ReimbursementCategory(str, enum.Enum):
    travel = "travel"
    medical = "medical"
    food = "food"
    communication = "communication"
    training = "training"
    other = "other"


class ReimbursementStatus(str, enum.Enum):
    draft = "draft"            # being prepared by the employee
    submitted = "submitted"    # awaiting review
    approved = "approved"      # approved, awaiting payment
    rejected = "rejected"      # declined
    paid = "paid"              # disbursed


class ReimbursementClaim(Base, TimestampMixin):
    """One employee's expense claim."""

    __tablename__ = "reimbursement_claims"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    category: Mapped[ReimbursementCategory] = mapped_column(
        SAEnum(ReimbursementCategory, name="reimbursementcategory", native_enum=False),
        default=ReimbursementCategory.other,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approved_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[ReimbursementStatus] = mapped_column(
        SAEnum(ReimbursementStatus, name="reimbursementstatus", native_enum=False),
        default=ReimbursementStatus.draft,
        nullable=False,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)

    items: Mapped[list[ReimbursementItem]] = relationship(
        "ReimbursementItem", back_populates="claim", lazy="noload"
    )
    employee: Mapped[Employee] = relationship("Employee", lazy="noload")


class ReimbursementItem(Base, TimestampMixin):
    """A single expense line within a claim."""

    __tablename__ = "reimbursement_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("reimbursement_claims.id"),
        nullable=False, index=True,
    )
    expense_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Label only (e.g. "taxi_receipt.pdf") — never the document content.
    receipt_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    claim: Mapped[ReimbursementClaim] = relationship(
        "ReimbursementClaim", back_populates="items", lazy="noload"
    )
