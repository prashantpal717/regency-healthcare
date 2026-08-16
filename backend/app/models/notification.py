"""Notification model — multi-channel patient notification system.

Tracks in-app and SMS notifications for appointment reminders, lab report
releases, prescription status changes, billing alerts, and caregiver
invitations.

SMS dispatch uses a local stub (logs to file). WhatsApp dispatch (Aria-on-
WhatsApp programme) integrates the Meta Cloud API directly — see
``app/services/whatsapp_service.py`` and ``app/models/whatsapp_message.py``
for the outbound send + delivery-status tracking that backs this channel.

Notification status lifecycle::

    pending → sent → read
    pending → failed
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    JSON,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


class NotificationEventType(str, enum.Enum):
    appointment_confirmed = "appointment_confirmed"
    appointment_reminder = "appointment_reminder"
    appointment_cancelled = "appointment_cancelled"
    lab_report_released = "lab_report_released"
    critical_lab_value = "critical_lab_value"
    prescription_ready = "prescription_ready"
    refill_approved = "refill_approved"
    refill_rejected = "refill_rejected"
    invoice_generated = "invoice_generated"
    payment_recorded = "payment_recorded"
    caregiver_invite = "caregiver_invite"
    # HR programme (P3.S5 — HR alerts & notifications). VARCHAR enum →
    # no migration needed to add members.
    license_expiring = "license_expiring"
    license_expired = "license_expired"
    credentialing_due = "credentialing_due"
    privilege_expiring = "privilege_expiring"
    cme_shortfall = "cme_shortfall"
    leave_decided = "leave_decided"
    # Feedback ecosystem Phase 2 — "you said, we did" service-recovery closure.
    feedback_recovery_resolved = "feedback_recovery_resolved"
    payslip_ready = "payslip_ready"
    # Aria-on-WhatsApp Phase 3 — no-show prevention engine. VARCHAR enum →
    # no migration needed to add members.
    whatsapp_noshow_escalated = "whatsapp_noshow_escalated"
    # Aria-on-WhatsApp Phase 4 — conversational adapter hands off to Front
    # Desk when the graph sets requires_handoff (emergency / off-scope /
    # consent-declined), the same escalation contract as web Aria.
    whatsapp_aria_handoff = "whatsapp_aria_handoff"
    # Aria-on-WhatsApp Phase 7 — the analytics pipeline flagged a conversation
    # whose sentiment crossed WHATSAPP_ANALYTICS_NEGATIVE_ALERT_THRESHOLD.
    # Distinct from whatsapp_aria_handoff: that one fires live when the graph
    # asks for a human, this one fires after the fact on a conversation nobody
    # escalated but that went badly anyway — the ones that would otherwise be
    # discovered only in a monthly report, if at all.
    whatsapp_negative_sentiment = "whatsapp_negative_sentiment"
    # IPD portal Phase 3 — nightly EDD reminder job. VARCHAR enum → no
    # migration needed to add members.
    ipd_edd_reminder = "ipd_edd_reminder"
    general = "general"


class NotificationChannel(str, enum.Enum):
    in_app = "in_app"
    sms = "sms"
    whatsapp = "whatsapp"


class NotificationStatus(str, enum.Enum):
    pending = "pending"
    sent = "sent"
    failed = "failed"
    read = "read"


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    event_type: Mapped[NotificationEventType] = mapped_column(
        SAEnum(NotificationEventType, name="notificationeventtype", native_enum=False), nullable=False
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        SAEnum(NotificationChannel, name="notificationchannel", native_enum=False), nullable=False
    )
    title_en: Mapped[str] = mapped_column(String, nullable=False)
    title_hi: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    message_en: Mapped[str] = mapped_column(Text, nullable=False)
    message_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[NotificationStatus] = mapped_column(
        SAEnum(NotificationStatus, name="notificationstatus", native_enum=False), nullable=False
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    extra_data: Mapped[Optional[dict[str, Any]]] = mapped_column("metadata", JSON, nullable=True)
    action_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
