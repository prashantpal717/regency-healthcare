"""Pydantic schemas for Performance / PMS (appraisals, HITL AI summary)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Cycles ────────────────────────────────────────────────────────────
class CycleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    period_label: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None


class CycleInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    period_label: str | None = None
    status: str
    starts_on: date | None = None
    ends_on: date | None = None
    appraisal_count: int | None = None


# ── Goals ─────────────────────────────────────────────────────────────
class GoalCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    weight: float = Field(default=1.0, ge=0)


class GoalInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str | None = None
    weight: float
    self_rating: float | None = None
    manager_rating: float | None = None
    comments: str | None = None


class GoalRating(BaseModel):
    goal_id: UUID
    rating: float = Field(ge=0, le=5)
    comments: str | None = None


# ── Appraisals ────────────────────────────────────────────────────────
class AppraisalOpen(BaseModel):
    cycle_id: UUID
    employee_id: UUID
    manager_id: UUID | None = None
    goals: list[GoalCreate] = Field(default_factory=list)


class SelfReviewSubmit(BaseModel):
    self_rating: float | None = Field(default=None, ge=0, le=5)
    self_comments: str | None = None
    goals: list[GoalRating] = Field(default_factory=list)


class ManagerReviewSubmit(BaseModel):
    manager_rating: float | None = Field(default=None, ge=0, le=5)
    manager_comments: str | None = None
    goals: list[GoalRating] = Field(default_factory=list)


class SummaryDecision(BaseModel):
    action: str = Field(description="accept | reject")


class SummaryRequest(BaseModel):
    language: str = "en"


class AppraisalInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    cycle_id: UUID
    employee_id: UUID
    employee_name: str
    manager_id: UUID | None = None
    status: str
    self_rating: float | None = None
    self_comments: str | None = None
    self_submitted_at: datetime | None = None
    manager_rating: float | None = None
    manager_comments: str | None = None
    overall_rating: float | None = None
    finalized_at: datetime | None = None
    ai_summary_draft: str | None = None
    ai_summary_status: str
    goals: list[GoalInfo] = Field(default_factory=list)
