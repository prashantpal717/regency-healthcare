"""Deterministic, bilingual rule-based lab-report summary generator.

This is the **floor** of the lab interpretation pipeline (design §4): it
always produces a valid EN + HI summary from the flagged result items,
with zero model dependency. The L2 LangGraph node only *enriches* this
text; it never replaces it, and a pathologist always signs it out (HITL).

Pure function — given the panel name and the flagged items, returns
``(summary_en, summary_hi)``. No DB, no I/O.
"""

from __future__ import annotations

from typing import Any

from app.models.lab_report import LabResultStatus

_STATUS_EN = {
    LabResultStatus.low: "low",
    LabResultStatus.high: "high",
    LabResultStatus.critical: "critically abnormal",
}
_STATUS_HI = {
    LabResultStatus.low: "कम",
    LabResultStatus.high: "अधिक",
    LabResultStatus.critical: "गंभीर रूप से असामान्य",
}


def _ref_text(ref_low: float | None, ref_high: float | None) -> str:
    if ref_low is not None and ref_high is not None:
        return f"{ref_low:g}–{ref_high:g}"
    if ref_low is not None:
        return f"≥ {ref_low:g}"
    if ref_high is not None:
        return f"≤ {ref_high:g}"
    return ""


def build_summary(
    panel_name_en: str,
    panel_name_hi: str | None,
    items: list[dict[str, Any]],
) -> tuple[str, str]:
    """Build (summary_en, summary_hi) from flagged result items.

    Each item dict needs: ``name_en``, ``name_hi``, ``value``, ``unit``,
    ``status`` (:class:`LabResultStatus`), ``ref_low``, ``ref_high``.
    """
    panel_hi = panel_name_hi or panel_name_en
    total = len(items)
    abnormal = [i for i in items if i["status"] != LabResultStatus.normal]
    critical = [i for i in items if i["status"] == LabResultStatus.critical]

    if not abnormal:
        en = (
            f"All {total} result(s) in the {panel_name_en} are within normal "
            f"limits. No action is indicated based on these values alone."
        )
        hi = (
            f"{panel_hi} के सभी {total} परिणाम सामान्य सीमा में हैं। "
            f"केवल इन मानों के आधार पर किसी कार्रवाई की आवश्यकता नहीं है।"
        )
        return en, hi

    lines_en: list[str] = []
    lines_hi: list[str] = []
    for i in abnormal:
        ref = _ref_text(i.get("ref_low"), i.get("ref_high"))
        ref_en = f" (reference {ref} {i['unit']})" if ref else ""
        ref_hi = f" (संदर्भ {ref} {i['unit']})" if ref else ""
        lines_en.append(
            f"{i['name_en']} is {_STATUS_EN[i['status']]} at {i['value']:g} {i['unit']}{ref_en}."
        )
        name_hi = i.get("name_hi") or i["name_en"]
        lines_hi.append(
            f"{name_hi} {i['value']:g} {i['unit']} पर {_STATUS_HI[i['status']]} है{ref_hi}।"
        )

    head_en = (
        f"{len(abnormal)} of {total} result(s) in the {panel_name_en} are "
        f"outside the reference range:"
    )
    head_hi = f"{panel_hi} के {total} में से {len(abnormal)} परिणाम संदर्भ सीमा से बाहर हैं:"

    crit_en = crit_hi = ""
    if critical:
        names = ", ".join(i["name_en"] for i in critical)
        crit_en = (
            f" ⚠ Critical value(s) detected ({names}) — clinical correlation and "
            f"prompt review are advised."
        )
        crit_hi = (
            f" ⚠ गंभीर मान पाए गए ({names}) — नैदानिक सहसंबंध और शीघ्र समीक्षा की सलाह दी जाती है।"
        )

    en = head_en + " " + " ".join(lines_en) + crit_en
    hi = head_hi + " " + " ".join(lines_hi) + crit_hi
    return en, hi
