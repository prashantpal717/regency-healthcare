"""Bilingual (English / Hindi) tests for the analytics platform (M5).

Covers: Devanagari language auto-detection, Hindi answers via the certified
metric's Hindi label, bilingual no-data and blocked messages.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from app.analytics.nodes import _detect_language, guardrail_node, respond_blocked_node
from app.models.operations_metric import AlertLevel, OperationsMetric, TrendDirection
from app.services import analytics_service


@pytest.fixture(autouse=True)
def _synthetic_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analytics_service.settings, "ANALYTICS_SYNTHETIC_DATA", True, raising=False)
    monkeypatch.setattr("app.analytics.planner.settings.OPENAI_API_KEY", "", raising=False)


def _has_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def test_detects_hindi_from_devanagari() -> None:
    assert _detect_language("बेड अधिभोग क्या है", "en") == "hi"
    assert _detect_language("what is bed occupancy", "en") == "en"


def test_guardrail_sets_language_from_script() -> None:
    out = guardrail_node({"question": "आईसीयू अधिभोग दर क्या है?"})
    assert out["language"] == "hi"


def test_blocked_message_is_bilingual() -> None:
    assert _has_devanagari(respond_blocked_node({"language": "hi"})["answer"])
    assert not _has_devanagari(respond_blocked_node({"language": "en"})["answer"])


async def test_hindi_answer_uses_hindi_metric_label(db, hospital) -> None:
    db.add(
        OperationsMetric(
            hospital_id=hospital.id, metric_type="bed_occupancy",
            value_current=Decimal("82"), unit="%", trend_direction=TrendDirection.up,
            trend_value=Decimal("1"), alert_level=AlertLevel.warn,
        )
    )
    await db.commit()

    out = await analytics_service.ask(
        db, question="bed occupancy", language="hi",
        role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["decision"] == "answered"
    # Answer rendered in Hindi via the metric's Hindi label (बेड अधिभोग दर).
    assert _has_devanagari(out["answer"])
    assert "बेड अधिभोग" in out["answer"]


async def test_hindi_no_data_message(db) -> None:
    out = await analytics_service.ask(
        db, question="जीवन का अर्थ क्या है?", language="en",  # Devanagari → auto hi
        role="leadership_analytics", user_id=uuid.uuid4(),
    )
    assert out["decision"] == "no_data"
    assert _has_devanagari(out["answer"])
