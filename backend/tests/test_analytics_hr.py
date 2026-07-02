"""Integration tests for the HR domain (M4) — certified headcount end-to-end."""

from __future__ import annotations

import uuid

import pytest

from app.analytics.agent import run_domain_agent
from app.models.employee import EmployeeStatus, EmploymentType
from app.services import analytics_service


@pytest.fixture(autouse=True)
def _synthetic_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analytics_service.settings, "ANALYTICS_SYNTHETIC_DATA", True, raising=False)
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


async def _seed_employees(db, hospital) -> None:
    from app.models.employee import Employee

    for i, active in enumerate([True, True, False]):  # 2 active, 1 inactive
        db.add(
            Employee(
                hospital_id=hospital.id,
                employee_code=f"E{i}",
                full_name=f"Employee {i}",
                employment_type=EmploymentType.full_time,
                status=EmployeeStatus.active,
                is_active=active,
            )
        )
    await db.commit()


async def test_hr_active_headcount_certified(db, hospital) -> None:
    await _seed_employees(db, hospital)
    res = await run_domain_agent("hr", "what is the active headcount?", role="leadership_analytics")

    assert res.error is None
    assert len(res.outputs) == 1
    out = res.outputs[0]
    assert out.certified is True
    assert out.metric_key == "active_headcount"
    assert out.rows[0]["active_headcount"] == 2  # inactive excluded


async def test_hr_question_routes_and_answers(db, hospital) -> None:
    await _seed_employees(db, hospital)
    out = await analytics_service.ask(
        db, question="active headcount", language="en",
        role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["decision"] == "answered"
    assert out["domains"] == ["hr"]
    assert out["certified"] is True
    assert out["metrics_used"] == ["active_headcount"]
