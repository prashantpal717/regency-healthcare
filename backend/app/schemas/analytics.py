"""Pydantic schemas for the AI Analytics platform (leadership chat).

Transport contracts only. The ``/ask`` response deliberately surfaces the
grounding evidence (route taken, domains, generated SQL, tables, row count)
so the UI can show "how this number was produced" — the no-hallucination
transparency promise. In M1 the evidence fields are present but mostly empty;
they fill in from M2.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AnalyticsTurn(BaseModel):
    """One prior conversation turn (multi-turn context; used from M2)."""

    role: str  # "user" | "assistant"
    content: str


class AnalyticsAsk(BaseModel):
    """Request body for ``POST /api/analytics/ask``."""

    question: str = Field(min_length=1, max_length=2000)
    language: str = "en"  # "en" | "hi"
    history: list[AnalyticsTurn] = Field(default_factory=list)

    model_config = ConfigDict(str_strip_whitespace=True)


class AnalyticsAnswer(BaseModel):
    """Response for ``POST /api/analytics/ask``.

    ``decision`` is one of ``answered`` | ``blocked`` | ``no_data``. The
    evidence fields back the transparency UI and mirror the ``analytics_audit``
    row written for the same request.
    """

    answer: str
    decision: str
    route: str | None = None
    blocked_reason: str | None = None
    domains: list[str] = Field(default_factory=list)
    generated_sql: dict[str, str] = Field(default_factory=dict)
    tables_touched: list[str] = Field(default_factory=list)
    row_count: int | None = None


class AnalyticsHealth(BaseModel):
    """Response for ``GET /api/analytics/health`` — the model-config seam state.

    Lets the demo (and ops) confirm at a glance which provider/model is active,
    its endpoint geography, and whether the fail-closed guard currently permits
    inference against the configured database.
    """

    provider: str
    model: str
    geography: str
    region: str | None
    allowed_for_real_data: bool
    synthetic_database: bool
    inference_allowed: bool
