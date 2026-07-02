"""M7 tests — multi-table resolution, capability-aware no-data, deep insights.

Covers the upgrades that fix the "3+ table question → 'I don't have an
answer'" failure mode:
  - one question naming several certified metrics runs ALL of them (offline);
  - a certified 3-table join (employees ⋈ departments ⋈ hospitals) executes;
  - shadow-filtering keeps "icu occupancy" from dragging in the bed metric;
  - no-data answers state what IS answerable (suggestions);
  - the answer payload carries output-filtered results for the chart layer;
  - offline insights (highest/lowest + capacity flag) are computed from rows.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from app.analytics.domains import OPERATIONS
from app.analytics.planner import plan
from app.analytics.semantic import match_metrics
from app.models.employee import Employee, EmployeeStatus, EmploymentType
from app.models.operations_metric import AlertLevel, OperationsMetric, TrendDirection
from app.services import analytics_service


@pytest.fixture(autouse=True)
def _synthetic_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analytics_service.settings, "ANALYTICS_SYNTHETIC_DATA", True, raising=False)
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


# ── Planning: multi-metric + shadow filter ────────────────────────────────────


async def test_question_naming_two_metrics_plans_both() -> None:
    res = await plan(OPERATIONS, "compare bed occupancy and icu occupancy")
    assert len(res.items) == 2
    assert set(res.metric_keys) == {"bed_occupancy", "icu_occupancy"}
    assert res.certified is True


def test_shadow_filter_keeps_specific_metric_only() -> None:
    # "occupancy" (bed alias) is inside "icu occupancy" → bed must be dropped.
    matches = match_metrics("operations", "show me icu occupancy")
    assert [m.key for m in matches] == ["icu_occupancy"]


def test_hr_three_table_metric_loads_in_scope() -> None:
    from app.analytics.domains import HR
    from app.analytics.semantic import get_metric
    from app.analytics.validator import validate_select

    metric = get_metric("hr", "staffing_by_branch")
    assert metric is not None
    vq = validate_select(metric.sql, HR.tables)
    # A genuine 3-table certified join.
    assert set(vq.tables) == {"employees", "departments", "hospitals"}


# ── Execution: multi-metric single-domain + 3-table join end-to-end ─────────


async def _seed_ops_two_metrics(db, hospital) -> None:
    for metric_type, value in (("bed_occupancy", "82"), ("icu_occupancy", "91")):
        db.add(
            OperationsMetric(
                hospital_id=hospital.id, metric_type=metric_type,
                value_current=Decimal(value), unit="%", trend_direction=TrendDirection.up,
                trend_value=Decimal("1"), alert_level=AlertLevel.warn,
            )
        )
    await db.commit()


async def test_single_domain_multi_metric_answers_both(db, hospital) -> None:
    await _seed_ops_two_metrics(db, hospital)
    out = await analytics_service.ask(
        db, question="compare bed occupancy and icu occupancy",
        language="en", role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["decision"] == "answered"
    assert out["route"] == "fast"  # one domain — no planner needed
    assert set(out["metrics_used"]) == {"bed_occupancy", "icu_occupancy"}
    assert len(out["results"]) == 2  # one result set per metric, for the charts
    assert out["certified"] is True


async def test_three_table_join_executes(db, hospital) -> None:
    from app.models.employee import Department

    dept = Department(hospital_id=hospital.id, name_en="Cardiology")
    db.add(dept)
    await db.flush()
    for i in range(3):
        db.add(
            Employee(
                hospital_id=hospital.id, department_id=dept.id,
                employee_code=f"T{i}", full_name=f"T {i}",
                employment_type=EmploymentType.full_time,
                status=EmployeeStatus.active, is_active=True,
            )
        )
    await db.commit()

    out = await analytics_service.ask(
        db, question="show staffing by branch", language="en",
        role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["decision"] == "answered"
    assert out["metrics_used"] == ["staffing_by_branch"]
    assert {"employees", "departments", "hospitals"} <= set(out["tables_touched"])
    row = out["results"][0]["rows"][0]
    assert row["headcount"] == 3
    assert row["department"] == "Cardiology"


# ── Guardrail: no-data states what IS available ──────────────────────────────


async def test_no_data_lists_available_capabilities(db) -> None:
    out = await analytics_service.ask(
        db, question="what is the meaning of life?", language="en",
        role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["decision"] == "no_data"
    assert out["suggestions"], "no-data must state what the domain CAN answer"
    # The refusal text itself names the available certified metrics.
    assert "certified metrics" in out["answer"]


# ── Deep-insight layer (offline, deterministic) ───────────────────────────────


def test_offline_insights_highest_lowest_and_capacity_flag() -> None:
    from app.analytics.synth import _insights

    outputs = [
        {
            "domain": "operations", "label_en": "Operations", "label_hi": "संचालन",
            "metric_key": "bed_occupancy",
            "metric_label_en": "Bed occupancy rate", "metric_label_hi": "बेड अधिभोग दर",
            "columns": ["branch", "bed_occupancy_pct"],
            "rows": [
                {"branch": "Lucknow", "bed_occupancy_pct": 91},
                {"branch": "Gorakhpur", "bed_occupancy_pct": 68},
            ],
        }
    ]
    notes = _insights(outputs, "en")
    assert any("highest Lucknow (91)" in n for n in notes)
    # 91 ≥ 85 on an occupancy metric → capacity flag with a recommendation.
    assert any("review capacity" in n for n in notes)
