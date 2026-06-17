"""Pydantic schemas for Onboarding (cases + checklist tasks)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Cases ─────────────────────────────────────────────────────────────
class CaseCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    email: str | None = None
    phone: str | None = None
    designation_title: str | None = None
    department_id: UUID | None = None
    hospital_id: UUID
    join_date: date | None = None
    employment_type: str = "full_time"
    source_application_id: UUID | None = None
    seed_checklist: bool = True


class StatusUpdate(BaseModel):
    status: str


class ProgressInfo(BaseModel):
    required_total: int
    verified_count: int
    percent: int
    ready_to_complete: bool


# ── Tasks ─────────────────────────────────────────────────────────────
class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str = "document"
    assignee: str = "candidate"
    is_required: bool = True
    order_index: int = 0


class TaskSubmit(BaseModel):
    document_name: str | None = Field(default=None, max_length=200)


class TaskVerify(BaseModel):
    action: str = Field(description="verify | reject")
    note: str | None = None


class TaskInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    title: str
    category: str
    is_required: bool
    assignee: str
    status: str
    document_name: str | None = None
    review_note: str | None = None
    order_index: int


class CaseInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    designation_title: str | None = None
    department_id: UUID | None = None
    hospital_id: UUID
    join_date: date | None = None
    employment_type: str
    status: str
    employee_id: UUID | None = None
    notes: str | None = None
    tasks: list[TaskInfo] = Field(default_factory=list)
    progress: ProgressInfo
