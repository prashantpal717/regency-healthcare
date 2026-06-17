"""Pydantic schemas for the HR Copilot (advisory, read-only assistant)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class CopilotTurn(BaseModel):
    """One prior conversation turn (for multi-turn context)."""

    role: str  # "user" | "assistant"
    content: str


class CopilotAsk(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[CopilotTurn] = Field(default_factory=list)
    language: str = "en"
    hospital_id: UUID | None = None


class CopilotResponse(BaseModel):
    answer: str
    context: dict[str, Any]


class CopilotContext(BaseModel):
    """The live HR snapshot used to ground answers (also the sidebar payload)."""

    headcount: dict[str, Any]
    licences: dict[str, Any]
    credentialing: dict[str, Any]
    nabh_hrm: dict[str, Any]
    recruitment: dict[str, Any]
    leave: dict[str, Any]
