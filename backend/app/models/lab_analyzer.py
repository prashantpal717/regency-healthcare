"""Analyzer-result model — raw inbound machine messages (L2-A).

A laboratory analyzer (Sysmex, Roche, Beckman, Erba …) reports results
over HL7 or ASTM. :class:`AnalyzerResult` is the *landing table* for those
messages: the raw payload is stored verbatim for audit/replay, then the
ingest service parses it, matches the barcode to a specimen → order, and
populates the structured result items.

In production a driver speaks HL7/ASTM over TCP/serial; in dev/offline a
deterministic **simulator** generates plausible values and feeds the same
ingest path — mirroring the ``DemoClient`` fallback used for the LLM
features, so the demo works with no hardware and no keys.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class AnalyzerProtocol(str, enum.Enum):
    hl7 = "hl7"
    astm = "astm"
    manual = "manual"
    simulator = "simulator"


class AnalyzerResultStatus(str, enum.Enum):
    pending = "pending"      # received, not yet processed
    matched = "matched"      # barcode resolved → results populated
    unmatched = "unmatched"  # no specimen for this barcode
    error = "error"          # parse / processing failure


class AnalyzerResult(Base, TimestampMixin):
    """One inbound analyzer message (raw + processing outcome)."""

    __tablename__ = "analyzer_results"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    worklist_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_worklists.id"), nullable=True
    )
    barcode: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    protocol: Mapped[AnalyzerProtocol] = mapped_column(
        SAEnum(AnalyzerProtocol, name="analyzerprotocol", native_enum=False),
        nullable=False,
        default=AnalyzerProtocol.simulator,
    )
    analyzer_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    # The verbatim inbound message (HL7/ASTM text or a normalized JSON blob).
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    matched_order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("lab_orders.id"), nullable=True
    )
    status: Mapped[AnalyzerResultStatus] = mapped_column(
        SAEnum(AnalyzerResultStatus, name="analyzerresultstatus", native_enum=False),
        nullable=False,
        default=AnalyzerResultStatus.pending,
        index=True,
    )
    # How many structured readings were applied (matched), or 0.
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
