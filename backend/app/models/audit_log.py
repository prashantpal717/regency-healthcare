"""Append-only audit trail for mutating API calls.

The ``AuditMiddleware`` writes a row here for every POST / PATCH / PUT /
DELETE that hits ``/api/patients/*``.  Rows are **never updated or
deleted** — the table is a compliance-grade write-once log.

Each entry captures the actor (``user_id``), the HTTP verb (``action``),
the target resource (``resource_type`` + ``resource_id``), origin info
(``ip_address``, ``user_agent``), and the ``request_id`` injected by
``RequestIDMiddleware`` so logs and audit events can be correlated.

``metadata_`` (column name ``metadata`` in the DB — the trailing
underscore avoids shadowing Python's built-in) stores arbitrary
key-value context that varies by endpoint.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import DateTime, JSON, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AuditLog(Base):
    """Append-only audit trail. No UPDATE or DELETE — enforced at app layer."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=True
    )
    action: Mapped[str] = mapped_column(String, nullable=False)
    resource_type: Mapped[str] = mapped_column(String, nullable=False)
    resource_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=True
    )
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), nullable=True
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, server_default="{}", nullable=False
    )
