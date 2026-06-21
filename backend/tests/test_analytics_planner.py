"""Unit tests for the offline (demo) SQL planner.

With no LLM key, the planner maps representative Operations questions to canned
in-scope SELECTs, and returns None (→ honest "no data") when nothing matches.
"""

from __future__ import annotations

import pytest

from app.analytics.domains import OPERATIONS
from app.analytics.planner import generate_sql


@pytest.fixture(autouse=True)
def _force_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    # Force the deterministic offline path regardless of environment.
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


async def test_demo_plan_bed_occupancy() -> None:
    sql = await generate_sql(OPERATIONS, "What is the current bed occupancy?")
    assert sql is not None
    assert "operations_metrics" in sql
    assert "bed_occupancy" in sql


async def test_demo_plan_department_load() -> None:
    sql = await generate_sql(OPERATIONS, "Which department is busiest?")
    assert sql is not None
    assert "department_loads" in sql


async def test_demo_plan_opd_total() -> None:
    sql = await generate_sql(OPERATIONS, "How many OPD patients today?")
    assert sql is not None
    assert "opd_today" in sql


async def test_demo_plan_unanswerable_returns_none() -> None:
    sql = await generate_sql(OPERATIONS, "What is the meaning of life?")
    assert sql is None
