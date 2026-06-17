"""Pydantic schemas for Training / L&D (courses, sessions, records)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Courses ───────────────────────────────────────────────────────────
class CourseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str = "clinical"
    description: str | None = None
    is_mandatory: bool = False
    validity_days: int | None = Field(default=None, ge=1)


class CourseInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    category: str
    description: str | None = None
    is_mandatory: bool
    validity_days: int | None = None
    is_active: bool


# ── Sessions ──────────────────────────────────────────────────────────
class SessionCreate(BaseModel):
    course_id: UUID
    scheduled_on: date | None = None
    faculty: str | None = None
    venue: str | None = None
    capacity: int | None = Field(default=None, ge=1)


class SessionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    course_id: UUID
    course_title: str | None = None
    scheduled_on: date | None = None
    faculty: str | None = None
    venue: str | None = None
    capacity: int | None = None
    status: str


# ── Records ───────────────────────────────────────────────────────────
class NominateRequest(BaseModel):
    session_id: UUID
    employee_ids: list[UUID] = Field(min_length=1)


class CompletionRequest(BaseModel):
    completed_on: date | None = None
    score: float | None = Field(default=None, ge=0, le=100)


class RecordInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str
    course_id: UUID
    session_id: UUID | None = None
    course_title: str
    is_mandatory: bool
    status: str
    completed_on: date | None = None
    expires_on: date | None = None
    expired: bool
    score: float | None = None
