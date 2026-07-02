"""Pydantic schemas for the AI Analytics platform (leadership chat).

Transport contracts only. The ``/ask`` response deliberately surfaces the
grounding evidence (route taken, domains, generated SQL, tables, row count)
so the UI can show "how this number was produced" — the no-hallucination
transparency promise. In M1 the evidence fields are present but mostly empty;
they fill in from M2.
"""

from __future__ import annotations

from typing import Any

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


class AnalyticsResultSet(BaseModel):
    """One executed result set — the unit the frontend chart layer renders.

    Rows are already output-filtered (per-role redaction + cap), so nothing in
    this payload can carry columns the caller's role may not see.
    """

    domain: str
    label_en: str
    label_hi: str
    metric_key: str | None = None
    metric_label_en: str | None = None
    metric_label_hi: str | None = None
    unit: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)


class AnalyticsAnswer(BaseModel):
    """Response for ``POST /api/analytics/ask``.

    ``decision`` is one of ``answered`` | ``blocked`` | ``no_data``. The
    evidence fields back the transparency UI and mirror the ``analytics_audit``
    row written for the same request. ``results`` carries the output-filtered
    rows for dynamic visualisation; ``suggestions`` lists what the consulted
    domains CAN answer when the decision is ``no_data``.
    """

    answer: str
    decision: str
    route: str | None = None
    intent: str | None = None
    blocked_reason: str | None = None
    # Deep-Agents-style plan (todos) for the cross-domain path; empty on fast path.
    plan: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    generated_sql: dict[str, str] = Field(default_factory=dict)
    tables_touched: list[str] = Field(default_factory=list)
    row_count: int | None = None
    # Certified semantic-layer provenance (M3): which reviewed metric(s) backed
    # the answer, and whether the answer is certified (vs. ad-hoc/exploratory).
    metrics_used: list[str] = Field(default_factory=list)
    certified: bool = False
    results: list[AnalyticsResultSet] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class MetricDefinition(BaseModel):
    """A certified semantic-layer metric — the "how was this calculated?" payload."""

    key: str
    domain: str
    label_en: str
    label_hi: str
    description: str
    unit: str
    grain: list[str] = Field(default_factory=list)
    tables: list[str] = Field(default_factory=list)
    sql: str
    owner: str
    approved_by: str
    version: int
    status: str


class AnalyticsAuditEntry(BaseModel):
    """One row of the analytics audit trail (the demo's audit view)."""

    id: str
    timestamp: str | None = None
    role: str | None = None
    language: str | None = None
    question: str
    route: str | None = None
    intent: str | None = None
    decision: str
    blocked_reason: str | None = None
    domains: list[str] = Field(default_factory=list)
    generated_sql: dict[str, str] = Field(default_factory=dict)
    tables_touched: list[str] = Field(default_factory=list)
    row_count: int | None = None
    result_hash: str | None = None
    metrics_used: list[str] = Field(default_factory=list)
    certified: bool | None = None
    provider: str | None = None
    model: str | None = None
    latency_ms: int | None = None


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
