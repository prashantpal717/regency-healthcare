"""Unit tests for the deterministic lab safety primitives.

Reference-range resolution, value flagging, and the rule-based summary are
the floor of the interpretation pipeline (design §4) — they must never
depend on a model, so they are pure and tested in isolation.
"""
from __future__ import annotations

import datetime as dt

from app.models.lab_report import LabResultStatus
from app.services import lab_reference as ref
from app.services import lab_summary


def test_sex_code_mapping():
    assert ref.sex_code("male") == "M"
    assert ref.sex_code("Female") == "F"
    assert ref.sex_code(None) == "A"
    assert ref.sex_code("other") == "A"


def test_age_years():
    dob = dt.date(2000, 6, 15)
    assert ref.age_years(dob, on=dt.date(2026, 6, 15)) == 26
    assert ref.age_years(dob, on=dt.date(2026, 6, 14)) == 25  # birthday not reached
    assert ref.age_years(None) is None


def test_resolve_range_sex_specific():
    ranges = [
        {"sex": "M", "age_min": 18, "age_max": 65, "ref_low": 13.0, "ref_high": 17.0},
        {"sex": "F", "age_min": 18, "age_max": 65, "ref_low": 12.0, "ref_high": 15.0},
    ]
    assert ref.resolve_range(ranges, age=40, sex="M") == (13.0, 17.0)
    assert ref.resolve_range(ranges, age=40, sex="F") == (12.0, 15.0)
    # No matching age band → no range.
    assert ref.resolve_range(ranges, age=5, sex="M") == (None, None)
    # Empty / qualitative.
    assert ref.resolve_range([], age=40, sex="A") == (None, None)


def test_resolve_range_any_sex():
    ranges = [{"sex": "A", "age_min": 0, "age_max": 120, "ref_low": 0.4, "ref_high": 4.0}]
    assert ref.resolve_range(ranges, age=30, sex="F") == (0.4, 4.0)


def test_flag_value_classification():
    f = ref.flag_value
    assert f(14.0, ref_low=13.0, ref_high=17.0) == LabResultStatus.normal
    assert f(11.0, ref_low=13.0, ref_high=17.0) == LabResultStatus.low
    assert f(19.0, ref_low=13.0, ref_high=17.0) == LabResultStatus.high
    # Critical thresholds win over plain hi/lo.
    assert f(6.5, ref_low=13.0, ref_high=17.0, critical_low=7.0) == LabResultStatus.critical
    assert f(21.0, ref_low=13.0, ref_high=17.0, critical_high=20.0) == LabResultStatus.critical
    # No bounds at all → normal.
    assert f(999.0, ref_low=None, ref_high=None) == LabResultStatus.normal


def test_summary_all_normal_is_bilingual():
    items = [
        {"name_en": "Haemoglobin", "name_hi": "हीमोग्लोबिन", "value": 14.0, "unit": "g/dL",
         "status": LabResultStatus.normal, "ref_low": 13.0, "ref_high": 17.0},
    ]
    en, hi = lab_summary.build_summary("CBC", "सीबीसी", items)
    assert "within normal limits" in en
    assert hi and "सामान्य" in hi


def test_summary_flags_critical():
    items = [
        {"name_en": "Haemoglobin", "name_hi": "हीमोग्लोबिन", "value": 6.5, "unit": "g/dL",
         "status": LabResultStatus.critical, "ref_low": 13.0, "ref_high": 17.0},
        {"name_en": "WBC", "name_hi": "डब्ल्यूबीसी", "value": 7.0, "unit": "10^3/uL",
         "status": LabResultStatus.normal, "ref_low": 4.0, "ref_high": 11.0},
    ]
    en, hi = lab_summary.build_summary("CBC", "सीबीसी", items)
    assert "Critical" in en and "Haemoglobin" in en
    assert "1 of 2" in en
    assert hi  # Hindi present
