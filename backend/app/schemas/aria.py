"""Pydantic schemas for the Aria chatbot and triage endpoints."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.doctor import DoctorSummary


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    language: Literal["en", "hi"] = "en"
    session_id: str


class TriageRequest(BaseModel):
    symptoms: str
    language: Literal["en", "hi"] = "en"


class TriageResponse(BaseModel):
    severity: Literal["emergency", "urgent", "routine"]
    recommended_specialty: str
    specialty_id: UUID | None = None
    emergency: bool
    confidence: float
    suggested_doctors: list[DoctorSummary] = []
