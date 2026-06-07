"""Statutory computation (HR programme S4).

Computes Indian payroll statutory deductions (employee side) and employer
contributions from effective-dated, table-driven :class:`StatutoryConfig`
rows — PF, ESIC, Professional Tax, Labour Welfare Fund, and TDS. Money is
integer paise (``app.services.billing.money``). Pure logic: no FastAPI.

⚠️ All rates/slabs come from the config table (data, not code) and MUST be
verified against EPFO / ESIC / state PT & LWF / Income-Tax portals before
production. TDS is config-gated and computes 0 in S4 — full 24Q / Form 16 is
S4.1. TODO(prashant): TDS computation + 24Q/Form 16 generation (S4.1).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.statutory import Statute, StatutoryConfig
from app.services.billing.money import apply_pct


async def _active_config(
    db: AsyncSession, statute: Statute, state: str | None, on_date: date
) -> StatutoryConfig | None:
    """Latest active config for a statute (state-specific for PT/LWF) whose
    ``effective_from`` is on or before ``on_date``."""
    q = select(StatutoryConfig).where(
        StatutoryConfig.statute == statute,
        StatutoryConfig.is_active.is_(True),
        StatutoryConfig.effective_from <= on_date,
    )
    q = (
        q.where(StatutoryConfig.state == state)
        if state
        else q.where(StatutoryConfig.state.is_(None))
    )
    q = q.order_by(StatutoryConfig.effective_from.desc())
    return (await db.execute(q)).scalars().first()


def _pt_for_gross(slabs: list[dict[str, Any]], gross_paise: int) -> int:
    """Resolve the monthly PT amount for a gross from ascending slabs."""
    if not slabs:
        return 0
    ordered = sorted(slabs, key=lambda s: s.get("upto_paise") or float("inf"))
    for slab in ordered:
        ceiling = slab.get("upto_paise")
        if ceiling is None or gross_paise <= ceiling:
            return int(slab.get("amount_paise", 0))
    return int(ordered[-1].get("amount_paise", 0))


async def compute_for_payslip(
    db: AsyncSession,
    *,
    basic_paise: int,
    gross_paise: int,
    state: str | None,
    on_date: date,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(employee_deductions, employer_contributions)`` line items.

    Each item: ``{code, name_en, name_hi, amount_paise}``.
    """
    deductions: list[dict[str, Any]] = []
    employer: list[dict[str, Any]] = []
    month = on_date.month

    # ── Provident Fund (central) ──
    pf = await _active_config(db, Statute.pf, None, on_date)
    if pf:
        ceiling = int(pf.params.get("wage_ceiling_paise", basic_paise))
        pf_wage = min(basic_paise, ceiling)
        emp = apply_pct(pf_wage, pf.params.get("employee_pct", 0))
        empr = apply_pct(pf_wage, pf.params.get("employer_pct", 0))
        if emp:
            deductions.append(
                {
                    "code": "PF",
                    "name_en": "Provident Fund",
                    "name_hi": "भविष्य निधि",
                    "amount_paise": emp,
                }
            )
        if empr:
            employer.append(
                {
                    "code": "PF_ER",
                    "name_en": "PF (employer)",
                    "name_hi": "पीएफ (नियोक्ता)",
                    "amount_paise": empr,
                }
            )

    # ── ESIC (central) — only when gross within the wage ceiling ──
    esic = await _active_config(db, Statute.esic, None, on_date)
    if esic and gross_paise <= int(esic.params.get("wage_ceiling_paise", 0)):
        emp = apply_pct(gross_paise, esic.params.get("employee_pct", 0))
        empr = apply_pct(gross_paise, esic.params.get("employer_pct", 0))
        if emp:
            deductions.append(
                {"code": "ESIC", "name_en": "ESIC", "name_hi": "ईएसआईसी", "amount_paise": emp}
            )
        if empr:
            employer.append(
                {
                    "code": "ESIC_ER",
                    "name_en": "ESIC (employer)",
                    "name_hi": "ईएसआईसी (नियोक्ता)",
                    "amount_paise": empr,
                }
            )

    # ── Professional Tax (state) ──
    pt = await _active_config(db, Statute.pt, state, on_date)
    if pt:
        amount = _pt_for_gross(pt.params.get("slabs", []), gross_paise)
        if amount:
            deductions.append(
                {
                    "code": "PT",
                    "name_en": "Professional Tax",
                    "name_hi": "व्यवसाय कर",
                    "amount_paise": amount,
                }
            )

    # ── Labour Welfare Fund (state, cycle months) ──
    lwf = await _active_config(db, Statute.lwf, state, on_date)
    if lwf and month in (lwf.params.get("months") or []):
        emp = int(lwf.params.get("employee_paise", 0))
        empr = int(lwf.params.get("employer_paise", 0))
        if emp:
            deductions.append(
                {
                    "code": "LWF",
                    "name_en": "Labour Welfare Fund",
                    "name_hi": "श्रम कल्याण निधि",
                    "amount_paise": emp,
                }
            )
        if empr:
            employer.append(
                {
                    "code": "LWF_ER",
                    "name_en": "LWF (employer)",
                    "name_hi": "एलडब्ल्यूएफ (नियोक्ता)",
                    "amount_paise": empr,
                }
            )

    # ── TDS (central) — config-gated; full computation is S4.1 ──
    tds = await _active_config(db, Statute.tds, None, on_date)
    if tds and tds.params.get("enabled"):
        # Placeholder hook — real projection/regime maths lands in S4.1.
        pass

    return deductions, employer


async def list_configs(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        (
            await db.execute(
                select(StatutoryConfig)
                .where(StatutoryConfig.is_active.is_(True))
                .order_by(StatutoryConfig.statute, StatutoryConfig.state)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": c.id,
            "statute": c.statute.value,
            "state": c.state,
            "label": c.label,
            "params": c.params,
            "effective_from": c.effective_from,
            "is_active": c.is_active,
        }
        for c in rows
    ]
