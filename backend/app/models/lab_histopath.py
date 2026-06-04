"""Histopathology / cytology case model (L3-E).

Anatomic pathology is narrative, not numeric: a tissue/cytology specimen
is grossed, processed, examined microscopically, and signed out with a
descriptive diagnosis — so it doesn't fit the analyte/value result path.
:class:`HistopathCase` captures that workflow: specimen + clinical history,
the gross + microscopic descriptions, the diagnosis, and the pathologist
sign-out, progressing ``received → grossing → microscopy → reported``.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class HistopathStatus(str, enum.Enum):
    received = "received"
    grossing = "grossing"
    microscopy = "microscopy"
    reported = "reported"


class HistopathCase(Base, TimestampMixin):
    """One anatomic-pathology case (histopathology or cytology)."""

    __tablename__ = "histopath_cases"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"),
        nullable=False, index=True,
    )
    order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_orders.id"), nullable=True
    )
    accession_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    specimen_type: Mapped[str] = mapped_column(String(160), nullable=False)
    clinical_history: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    gross_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    microscopic_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    diagnosis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[HistopathStatus] = mapped_column(
        SAEnum(HistopathStatus, name="histopathstatus", native_enum=False),
        nullable=False, default=HistopathStatus.received, index=True,
    )
    pathologist_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    reported_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
