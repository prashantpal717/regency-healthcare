"""Unit tests for the planner — certified-metric-first, ad-hoc fallback.

With no LLM key, the planner answers ONLY from certified metrics (deterministic)
and returns no SQL when nothing matches (→ honest "no data").
"""

from __future__ import annotations

import pytest

from app.analytics.domains import OPERATIONS
from app.analytics.planner import plan


@pytest.fixture(autouse=True)
def _force_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    # No LLM → only the certified path is available.
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


async def test_plan_uses_certified_metric_for_bed_occupancy() -> None:
    res = await plan(OPERATIONS, "What is the current bed occupancy?")
    assert res.sql is not None
    assert res.certified is True
    assert res.metric_keys == ["bed_occupancy"]
    assert "bed_occupancy" in res.sql


async def test_plan_specific_alias_beats_generic() -> None:
    # "icu occupancy" must select icu_occupancy, not the generic bed occupancy.
    res = await plan(OPERATIONS, "show me icu occupancy")
    assert res.metric_keys == ["icu_occupancy"]


async def test_plan_department_metric() -> None:
    res = await plan(OPERATIONS, "Which department is busiest?")
    assert res.certified is True
    assert res.metric_keys == ["department_load"]


async def test_plan_unanswerable_returns_no_sql() -> None:
    res = await plan(OPERATIONS, "What is the meaning of life?")
    assert res.sql is None
    assert res.certified is False
    assert res.metric_keys == []
