"""Integration tests for the cross-domain planner path (M5).

Seeds Operations + Billing + HR, then asks a genuinely cross-domain question
and asserts the two-speed orchestrator takes the planner path, fans out to all
three domain agents, and synthesises one grounded answer.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.models.employee import Employee, EmployeeStatus, EmploymentType
from app.models.invoice import Invoice, InvoiceStatus
from app.models.operations_metric import AlertLevel, OperationsMetric, TrendDirection
from app.services import analytics_service


@pytest.fixture(autouse=True)
def _synthetic_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analytics_service.settings, "ANALYTICS_SYNTHETIC_DATA", True, raising=False)
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


async def _seed_all(db, hospital) -> None:
    db.add(
        OperationsMetric(
            hospital_id=hospital.id, metric_type="bed_occupancy",
            value_current=Decimal("82"), unit="%", trend_direction=TrendDirection.up,
            trend_value=Decimal("1"), alert_level=AlertLevel.warn,
        )
    )
    db.add(
        Invoice(
            patient_id=uuid.uuid4(), hospital_id=hospital.id, status=InvoiceStatus.paid,
            total=500000, amount_paid=400000, invoice_date=date.today(),
        )
    )
    for i, active in enumerate([True, True, False]):
        db.add(
            Employee(
                hospital_id=hospital.id, employee_code=f"E{i}", full_name=f"Emp {i}",
                employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
                is_active=active,
            )
        )
    await db.commit()


async def test_cross_domain_question_takes_planner_path(db, hospital) -> None:
    await _seed_all(db, hospital)
    out = await analytics_service.ask(
        db,
        question="compare bed occupancy, total collections and active headcount",
        language="en", role="leadership_analytics", user_id=uuid.uuid4(),
    )

    assert out["route"] == "planner"
    assert out["intent"] == "cross_domain"
    assert set(out["domains"]) == {"operations", "billing", "hr"}
    assert out["decision"] == "answered"
    assert out["certified"] is True
    assert {"bed_occupancy", "total_collected", "active_headcount"} <= set(out["metrics_used"])
    assert out["plan"]  # explicit planner todos recorded
    # Cross-domain summary mentions more than one domain figure.
    assert "Cross-domain summary" in out["answer"]


async def test_single_domain_question_takes_fast_path(db, hospital) -> None:
    await _seed_all(db, hospital)
    out = await analytics_service.ask(
        db, question="what is the bed occupancy?", language="en",
        role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["route"] == "fast"
    assert out["domains"] == ["operations"]
    assert out["plan"] == []
