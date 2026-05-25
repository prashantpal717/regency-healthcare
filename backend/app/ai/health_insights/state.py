"""Shared LangGraph state for the health-insights pipeline.

Flat ``TypedDict`` so each node can return a partial dict that LangGraph
merges into the running state without re-validating Pydantic objects.
The state intentionally carries *raw* patient data (the result of one DB
read) plus the LLM outputs — keeping intermediate values around makes
the trace debuggable in LangSmith.
"""

from __future__ import annotations

from typing import Any, Optional
from typing_extensions import TypedDict


class HealthInsightsState(TypedDict, total=False):
    # ── Inputs ────────────────────────────────────────────────────────
    patient_id: str
    language: str            # "en" | "hi"
    previous_score: Optional[int]

    # ── Gathered patient data ─────────────────────────────────────────
    patient:        dict[str, Any]   # name, age, gender, conditions, allergies
    latest_vitals:  Optional[dict[str, Any]]
    vitals_trend:   list[dict[str, Any]]
    medications:    list[dict[str, Any]]   # active only
    lab_findings:   list[dict[str, Any]]   # flagged + recent normal context
    recent_diagnoses: list[dict[str, Any]]

    # ── LLM outputs ───────────────────────────────────────────────────
    score:    int
    delta:    int
    factors:  list[dict[str, str]]   # [{label, impact: "+"/"-"/"~", note}]
    summary:  str

    # ── Bookkeeping ───────────────────────────────────────────────────
    error: Optional[str]
