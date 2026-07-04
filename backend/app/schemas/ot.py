"""Pydantic schemas for the slim OT (operation theatre) slate (`/api/ot/*`).

Transport concerns only — no business logic (see ``routers/CLAUDE.md`` #1).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OtTheatreItem(BaseModel):
    id: UUID
    hospital_id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    is_active: bool


class CreateBookingRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admission_id: UUID
    theatre_id: UUID
    surgeon_id: UUID
    anaesthetist_id: UUID | None = None
    procedure_name: str = Field(max_length=300)
    scheduled_start: datetime
    scheduled_end: datetime
    notes: str | None = Field(default=None, max_length=1000)


class OtBookingItem(BaseModel):
    id: UUID
    admission_id: UUID
    patient_name: str | None = None
    theatre_id: UUID
    theatre_name: str | None = None
    surgeon_id: UUID
    surgeon_name: str | None = None
    anaesthetist_id: UUID | None = None
    anaesthetist_name: str | None = None
    procedure_name: str
    scheduled_start: datetime
    scheduled_end: datetime
    status: str
    notes: str | None = None


class UpdateBookingStatusRequest(BaseModel):
    status: Literal["scheduled", "in_progress", "completed", "cancelled"]
