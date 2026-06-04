"""Deterministic reference-range resolution and result flagging.

Pure functions — no DB, no I/O, no model dependency beyond the result
status enum. These are the lab's *safety* primitives: deciding whether a
value is normal / low / high / critical must never depend on an LLM or
external service (the model is never on this path). Kept here so they are
trivially unit-testable.

Reference ranges are stored on ``TestCatalog.reference_ranges`` as a list
of dicts::

    [{"sex": "A"|"M"|"F", "age_min": 0, "age_max": 120,
      "ref_low": 13.0, "ref_high": 17.0}, ...]

``sex`` "A" matches anyone; bounds are inclusive.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from app.models.lab_report import LabResultStatus


def sex_code(gender: str | None) -> str:
    """Map a patient gender to the range ``sex`` code (M / F / A)."""
    g = (gender or "").lower()
    if g in ("male", "m"):
        return "M"
    if g in ("female", "f"):
        return "F"
    return "A"


def age_years(dob: date | None, *, on: date | None = None) -> int | None:
    """Whole years between ``dob`` and ``on`` (default today)."""
    if dob is None:
        return None
    ref = on or date.today()
    return ref.year - dob.year - ((ref.month, ref.day) < (dob.month, dob.day))


def resolve_range(
    reference_ranges: list[dict[str, Any]] | None,
    *,
    age: int | None,
    sex: str,
) -> tuple[Optional[float], Optional[float]]:
    """Pick the (ref_low, ref_high) row matching the patient's age + sex.

    Returns the first matching range; ``(None, None)`` when none match (a
    qualitative test or an unconfigured analyte).
    """
    if not reference_ranges:
        return (None, None)
    for r in reference_ranges:
        r_sex = (r.get("sex") or "A").upper()
        if r_sex not in ("A", sex):
            continue
        if age is not None:
            lo, hi = r.get("age_min"), r.get("age_max")
            if lo is not None and age < lo:
                continue
            if hi is not None and age > hi:
                continue
        return (r.get("ref_low"), r.get("ref_high"))
    return (None, None)


def flag_value(
    value: float,
    *,
    ref_low: float | None,
    ref_high: float | None,
    critical_low: float | None = None,
    critical_high: float | None = None,
) -> LabResultStatus:
    """Classify a numeric result. Critical thresholds win over hi/lo."""
    if critical_low is not None and value <= critical_low:
        return LabResultStatus.critical
    if critical_high is not None and value >= critical_high:
        return LabResultStatus.critical
    if ref_low is not None and value < ref_low:
        return LabResultStatus.low
    if ref_high is not None and value > ref_high:
        return LabResultStatus.high
    return LabResultStatus.normal
