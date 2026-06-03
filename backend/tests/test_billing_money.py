"""Unit tests for the billing money helpers (E1 — paise invariant).

Pure-function tests; no database required.
"""

from __future__ import annotations

import pytest

from app.services.billing.money import apply_pct, to_paise


@pytest.mark.parametrize(
    ("rupees", "expected"),
    [
        (0, 0),
        (1, 100),
        (1575, 157500),
        (78.75, 7875),       # exact-decimal money rounds cleanly
        (78.755, 7876),      # half-up to the nearest paisa
        (0.1, 10),           # binary-float trap handled by Decimal
        ("499.99", 49999),   # string input accepted
    ],
)
def test_to_paise(rupees, expected):
    assert to_paise(rupees) == expected


def test_to_paise_returns_int():
    assert isinstance(to_paise(100), int)


@pytest.mark.parametrize(
    ("amount_paise", "pct", "expected"),
    [
        (10000, 5, 500),     # 5% of ₹100.00
        (10000, 0, 0),
        (15750, 10, 1575),   # 10% of ₹157.50
        (7875, 18, 1418),    # GST 18% of ₹78.75 → ₹14.175 → 1418 paise (half-up)
    ],
)
def test_apply_pct(amount_paise, pct, expected):
    assert apply_pct(amount_paise, pct) == expected


def test_apply_pct_returns_int():
    assert isinstance(apply_pct(12345, 12), int)
