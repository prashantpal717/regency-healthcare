"""Pydantic schemas for the AI health-insights endpoint."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthFactor(BaseModel):
    """One contributor surfaced by the scoring model."""
    label:  str
    impact: Literal["+", "-", "~"]
    note:   str


class HealthInsightsResponse(BaseModel):
    """Returned by ``POST /api/patients/me/ai-insights/regenerate``."""
    score:        int = Field(..., ge=0, le=100)
    delta:        int
    summary:      str
    factors:      list[HealthFactor]
    generated_at: datetime
    model:        str
    ai_enabled:   bool
