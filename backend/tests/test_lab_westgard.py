"""Unit tests for the Westgard multirule evaluator (pure, deterministic)."""
from __future__ import annotations

from app.services import lab_westgard as w


def test_pass_within_2sd():
    assert w.evaluate([0.0, 0.5, -1.2, 1.8]) == (w.PASS, [])


def test_1_2s_warning():
    status, flags = w.evaluate([0.0, 2.3])
    assert status == w.WARNING
    assert flags == ["1-2s"]


def test_1_3s_reject():
    status, flags = w.evaluate([0.1, 3.4])
    assert status == w.FAIL
    assert "1-3s" in flags


def test_2_2s_reject():
    # Two consecutive on the same side, both > 2 SD.
    status, flags = w.evaluate([0.0, 2.4, 2.6])
    assert status == w.FAIL
    assert "2-2s" in flags


def test_r_4s_reject():
    # Consecutive runs spanning > 4 SD (e.g. -2.5 then +2.0).
    status, flags = w.evaluate([-2.5, 2.0])
    assert status == w.FAIL
    assert "R-4s" in flags


def test_4_1s_reject():
    status, flags = w.evaluate([1.2, 1.3, 1.1, 1.5])
    assert status == w.FAIL
    assert "4-1s" in flags


def test_10x_reject():
    status, flags = w.evaluate([0.2] * 10)
    assert status == w.FAIL
    assert "10x" in flags


def test_empty_history_passes():
    assert w.evaluate([]) == (w.PASS, [])
