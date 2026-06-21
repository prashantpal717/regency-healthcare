"""Unit tests for the certified semantic layer.

Covers: the loader's integrity guarantee (every shipped Operations metric is a
valid, in-scope SELECT), alias matching with specificity, and the
``list_metrics`` definition surface.
"""

from __future__ import annotations

import pytest

from app.analytics.domains import OPERATIONS, REGISTRY
from app.analytics.semantic import get_metric, get_metrics, load_metrics, match_metrics
from app.analytics.validator import validate_select
from app.services import analytics_service


def test_operations_metrics_load() -> None:
    metrics = get_metrics("operations")
    keys = {m.key for m in metrics}
    # The pilot metric set is present.
    assert {"bed_occupancy", "icu_occupancy", "opd_today", "department_load"} <= keys


def test_all_certified_metrics_are_valid_and_in_scope() -> None:
    # Integrity: every loaded metric's SQL is a single SELECT within the
    # Operations allow-list. (The loader excludes invalid ones, so this also
    # asserts none were silently dropped.)
    metrics = get_metrics("operations")
    assert len(metrics) >= 6
    for metric in metrics:
        assert metric.status == "certified"
        vq = validate_select(metric.sql, OPERATIONS.tables)  # raises if out of scope
        assert set(vq.tables) <= set(OPERATIONS.tables)


def test_loaded_metrics_have_bilingual_labels() -> None:
    for metric in get_metrics("operations"):
        assert metric.label_en
        assert metric.label_hi
        assert metric.label_hi != metric.label_en  # genuinely translated


def test_match_prefers_specific_alias() -> None:
    # "icu occupancy" contains "occupancy" (bed) and "icu occupancy" (icu);
    # the longer/more-specific alias must win.
    matches = match_metrics("operations", "what is the icu occupancy today?")
    assert matches[0].key == "icu_occupancy"


def test_match_returns_empty_for_unknown() -> None:
    assert match_metrics("operations", "what is the meaning of life?") == []


def test_get_metric_by_key() -> None:
    assert get_metric("operations", "bed_occupancy") is not None
    assert get_metric("operations", "nope") is None


def test_list_metrics_service_surface() -> None:
    defs = analytics_service.list_metrics("operations")
    assert defs
    sample = defs[0]
    # The "how was this calculated?" payload exposes SQL + governance metadata.
    for field in ("key", "label_en", "label_hi", "sql", "tables", "version", "approved_by"):
        assert field in sample


def test_load_metrics_cached() -> None:
    # Same cached object across calls (lru_cache).
    assert load_metrics() is load_metrics()


@pytest.mark.parametrize(
    ("domain", "expected"),
    [
        ("billing", {"total_invoiced", "total_collected", "outstanding_amount"}),
        ("hr", {"active_headcount", "headcount_by_department", "pending_leave_requests"}),
    ],
)
def test_billing_and_hr_metrics_load_and_are_in_scope(domain: str, expected: set[str]) -> None:
    metrics = get_metrics(domain)
    keys = {m.key for m in metrics}
    assert expected <= keys
    cfg = REGISTRY[domain]
    for metric in metrics:
        assert metric.status == "certified"
        vq = validate_select(metric.sql, cfg.tables)  # raises if out of scope
        assert set(vq.tables) <= set(cfg.tables)
