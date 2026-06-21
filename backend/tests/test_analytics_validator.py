"""Unit tests for the query validator — the structural isolation boundary.

These back the pitch's isolation claim at the SQL layer: a query may only be a
single SELECT over the calling domain's allow-listed tables; anything else
(cross-domain table, write statement, multiple statements) is refused before
execution.
"""

from __future__ import annotations

import pytest

from app.analytics.validator import SQLValidationError, validate_select

ALLOWED = frozenset({"operations_metrics", "hospitals", "department_loads"})


def test_valid_select_passes_and_injects_limit() -> None:
    vq = validate_select(
        "SELECT value_current FROM operations_metrics WHERE metric_type = 'bed_occupancy'",
        ALLOWED,
    )
    assert "operations_metrics" in vq.tables
    assert "limit" in vq.sql.lower()  # row cap injected


def test_join_within_allowlist_ok() -> None:
    sql = (
        "SELECT h.name_en, m.value_current FROM operations_metrics m "
        "JOIN hospitals h ON h.id = m.hospital_id"
    )
    vq = validate_select(sql, ALLOWED)
    assert set(vq.tables) == {"operations_metrics", "hospitals"}


def test_table_outside_allowlist_blocked() -> None:
    # The core isolation guarantee: a clinical table is refused for an
    # Operations-scoped query.
    with pytest.raises(SQLValidationError):
        validate_select("SELECT * FROM soap_notes", ALLOWED)


def test_cross_domain_join_blocked() -> None:
    sql = "SELECT * FROM operations_metrics m JOIN patients p ON p.id = m.hospital_id"
    with pytest.raises(SQLValidationError):
        validate_select(sql, ALLOWED)


def test_delete_blocked() -> None:
    with pytest.raises(SQLValidationError):
        validate_select("DELETE FROM operations_metrics", ALLOWED)


def test_insert_blocked() -> None:
    with pytest.raises(SQLValidationError):
        validate_select("INSERT INTO operations_metrics (metric_type) VALUES ('x')", ALLOWED)


def test_multiple_statements_blocked() -> None:
    with pytest.raises(SQLValidationError):
        validate_select("SELECT 1; SELECT 2", ALLOWED)


def test_existing_limit_preserved() -> None:
    vq = validate_select(
        "SELECT department_name FROM department_loads ORDER BY load_percent DESC LIMIT 3",
        ALLOWED,
    )
    assert "limit 3" in vq.sql.lower()
