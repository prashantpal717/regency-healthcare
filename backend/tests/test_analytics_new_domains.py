"""Tests for the Patients / Doctors / Inventory analytics domains (chatbot expansion).

Covers: the new domains are registered, their certified metrics load and are
single SELECTs within their own table allow-list (the isolation guarantee), the
classifier routes representative questions to the right domain, and the Patients
domain keeps PII columns on its redaction list (DPDP).
"""

from __future__ import annotations

import pytest

from app.analytics.domains import DOCTORS, INVENTORY, PATIENTS, REGISTRY
from app.analytics.nodes import classify_node
from app.analytics.semantic import get_metrics
from app.analytics.validator import validate_select


def test_new_domains_registered() -> None:
    assert {"patients", "doctors", "inventory"} <= set(REGISTRY)


@pytest.mark.parametrize(
    ("domain", "expected"),
    [
        (
            "patients",
            {
                "total_patients", "gender_split", "age_distribution",
                "patients_by_branch", "pediatric_patients", "senior_patients",
            },
        ),
        ("doctors", {"total_doctors", "doctors_by_specialty", "avg_experience", "avg_rating"}),
        ("inventory", {"total_stock_units", "low_stock_items", "expiring_soon", "stock_value"}),
    ],
)
def test_metrics_load_and_are_in_scope(domain: str, expected: set[str]) -> None:
    metrics = get_metrics(domain)
    keys = {m.key for m in metrics}
    assert expected <= keys, f"missing certified metrics for {domain}: {expected - keys}"
    cfg = REGISTRY[domain]
    for metric in metrics:
        assert metric.status == "certified"
        assert metric.label_en
        assert metric.label_hi
        vq = validate_select(metric.sql, cfg.tables)  # raises if out of scope
        assert set(vq.tables) <= set(cfg.tables)


@pytest.mark.parametrize(
    ("question", "domain"),
    [
        ("what is the patient gender split?", "patients"),
        ("show me the age distribution of patients", "patients"),
        ("how many doctors do we have by specialty?", "doctors"),
        ("what is the average doctor experience?", "doctors"),
        ("which items are low on stock?", "inventory"),
        ("how many batches are expiring soon?", "inventory"),
    ],
)
def test_classifier_routes_to_new_domain(question: str, domain: str) -> None:
    assert classify_node({"question": question})["domains"] == [domain]


def test_existing_domains_still_route_unchanged() -> None:
    # Regression: adding domains must not steal the pilot triad's questions.
    assert classify_node({"question": "what is our revenue this month?"})["domains"] == ["billing"]
    assert classify_node({"question": "what is the active headcount?"})["domains"] == ["hr"]
    assert classify_node({"question": "what is bed occupancy across branches?"})["domains"] == [
        "operations"
    ]


def test_metrics_are_dialect_portable() -> None:
    # Every metric must run on Postgres (prod) too: its Postgres form must be a
    # valid, in-scope SELECT with no SQLite-only functions, and the boolean
    # filters must not use `= 1` (Postgres rejects boolean = integer).
    from app.analytics.semantic import get_metrics

    for dom in ("patients", "doctors", "inventory"):
        cfg = REGISTRY[dom]
        for metric in get_metrics(dom):
            pg = metric.sql_for("postgres")
            low = pg.lower().replace(" ", "")
            assert "julianday" not in low, f"{dom}/{metric.key} leaks julianday"
            assert "date('now'" not in low, f"{dom}/{metric.key} leaks date('now')"
            assert "is_active=1" not in low, f"{dom}/{metric.key} uses boolean = 1"
            vq = validate_select(pg, cfg.tables, dialect="postgres")
            assert set(vq.tables) <= set(cfg.tables)


def test_patients_domain_redacts_pii() -> None:
    # DPDP: the Patients domain must mask direct identifiers on the ad-hoc path.
    for col in ("full_name", "date_of_birth", "abha_id"):
        assert col in PATIENTS.sensitive_columns


def test_doctors_and_inventory_allowlist_isolation() -> None:
    # A doctors query may not reach billing/HR tables, and inventory may not
    # reach clinical patient rows — the structural boundary.
    from app.analytics.validator import SQLValidationError

    with pytest.raises(SQLValidationError):
        validate_select("SELECT * FROM invoices", DOCTORS.tables)
    with pytest.raises(SQLValidationError):
        validate_select("SELECT * FROM patients", INVENTORY.tables)
