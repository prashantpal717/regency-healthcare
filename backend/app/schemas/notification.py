"""Pydantic schemas for the notification system."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class NotificationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    channel: str
    title_en: str
    title_hi: str | None = None
    message_en: str
    message_hi: str | None = None
    status: str
    sent_at: datetime | None = None
    read_at: datetime | None = None
    action_url: str | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    notifications: list[NotificationSummary] = []
    unread_count: int = 0
    total: int = 0


class NotificationPreferences(BaseModel):
    appointment_reminders: bool = True
    lab_report_alerts: bool = True
    prescription_updates: bool = True
    billing_alerts: bool = True
    sms_enabled: bool = True
