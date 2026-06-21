"""Unit tests for the output filter — role-based redaction + row cap."""

from __future__ import annotations

from app.analytics.output_filter import filter_rows


def test_redacts_hr_sensitive_columns_for_aggregate_role() -> None:
    rows = [{"full_name": "A Person", "headcount": 5, "net_pay": 99999}]
    out = filter_rows(rows, role="leadership_analytics", domain="hr")
    assert out[0]["full_name"] == "[redacted]"
    assert out[0]["net_pay"] == "[redacted]"
    assert out[0]["headcount"] == 5  # non-sensitive column passes through


def test_billing_redacts_identifiers() -> None:
    rows = [{"total_invoiced": 100000, "patient_id": "abc", "policy_no": "P123"}]
    out = filter_rows(rows, role="leadership_analytics", domain="billing")
    assert out[0]["total_invoiced"] == 100000
    assert out[0]["patient_id"] == "[redacted]"
    assert out[0]["policy_no"] == "[redacted]"


def test_operations_has_no_redaction() -> None:
    rows = [{"branch": "Kanpur", "bed_occupancy_pct": 82}]
    assert filter_rows(rows, role="leadership_analytics", domain="operations") == rows


def test_row_cap_enforced() -> None:
    rows = [{"x": i} for i in range(500)]
    out = filter_rows(rows, role="leadership_analytics", domain="operations", max_rows=10)
    assert len(out) == 10
