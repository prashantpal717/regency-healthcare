"""Integration test for the analytics audit view (M6)."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from app.models.operations_metric import AlertLevel, OperationsMetric, TrendDirection
from app.services import analytics_service


@pytest.fixture(autouse=True)
def _synthetic_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analytics_service.settings, "ANALYTICS_SYNTHETIC_DATA", True, raising=False)
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


async def test_recent_audit_returns_asked_question(db, hospital) -> None:
    db.add(
        OperationsMetric(
            hospital_id=hospital.id, metric_type="bed_occupancy",
            value_current=Decimal("82"), unit="%", trend_direction=TrendDirection.up,
            trend_value=Decimal("1"), alert_level=AlertLevel.warn,
        )
    )
    await db.commit()

    await analytics_service.ask(
        db, question="bed occupancy", language="en",
        role="leadership_analytics", user_id=uuid.uuid4(),
    )

    rows = await analytics_service.recent_audit(db, limit=10)
    assert rows
    top = rows[0]
    assert top["question"] == "bed occupancy"
    assert top["decision"] == "answered"
    assert top["metrics_used"] == ["bed_occupancy"]
    assert top["certified"] is True
    assert top["result_hash"]
    assert top["generated_sql"]  # SQL captured for the audit view
