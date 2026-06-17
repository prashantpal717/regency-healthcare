"""Pydantic schemas for Recruitment / ATS (resume parsing, HITL-gated).

Transport shapes for hiring requisitions and the candidate pipeline. The AI
resume parse is surfaced as ``ai_draft`` (+ ``ai_draft_status``) — the
unreviewed LLM output — separate from ``parsed_data``, the structured fields a
human has accepted (root CLAUDE.md rule #2).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Requisitions ──────────────────────────────────────────────────────
class RequisitionCreate(BaseModel):
    hospital_id: UUID
    department_id: UUID | None = None
    designation_id: UUID | None = None
    title: str = Field(min_length=1, max_length=160)
    description: str | None = None
    employment_type: str | None = None
    openings: int = Field(default=1, ge=1, le=999)


class RequisitionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hospital_id: UUID
    department_id: UUID | None = None
    designation_id: UUID | None = None
    title: str
    description: str | None = None
    employment_type: str | None = None
    openings: int
    status: str
    candidate_count: int | None = None


# ── Candidates ────────────────────────────────────────────────────────
class CandidateCreate(BaseModel):
    requisition_id: UUID
    full_name: str = Field(min_length=1, max_length=160)
    email: str | None = None
    phone: str | None = None
    source: str | None = None
    resume_text: str | None = None


class CandidateInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requisition_id: UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    source: str | None = None
    resume_text: str | None = None
    status: str
    # AI resume-parse HITL gate
    ai_draft: dict[str, Any] | None = None
    ai_draft_status: str
    parsed_data: dict[str, Any] | None = None
    parsed_at: datetime | None = None
    reviewed_at: datetime | None = None


class ParseDecision(BaseModel):
    action: str = Field(description="accept | reject")


class CandidateStatusUpdate(BaseModel):
    status: str
