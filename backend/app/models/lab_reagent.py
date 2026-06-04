"""Reagent-lot model — consumable traceability for NABL (L3-B).

NABL labs must trace which reagent lot produced a result. ``ReagentLot``
records each received lot with its quantity, expiry, and (optionally) the
analyte it serves. A derived status (ok / low / near-expiry / expired)
drives the reagent dashboard's alerts — the same FEFO-style discipline the
pharmacy applies to drug batches, scoped to the lab.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Optional

from sqlalchemy import (
    Date,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class ReagentLot(Base, TimestampMixin):
    """One received reagent lot."""

    __tablename__ = "reagent_lots"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    # Optional analyte this reagent serves (a catalogue test).
    test_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("test_catalog.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    lot_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    vendor: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    received_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
