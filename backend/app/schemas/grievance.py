"""Pydantic schemas for grievance ticket submission and management."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr


class GrievanceSubmitRequest(BaseModel):
    submitter_name: str
    submitter_email: EmailStr
    subject: str
    description: str
    patient_id: UUID | None = None


class GrievanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    submitter_name: str
    submitter_email: str
    subject: str
    status: str
    created_at: datetime
    resolved_at: datetime | None = None


class GrievanceStatusUpdate(BaseModel):
    status: str
    assigned_to: UUID | None = None
