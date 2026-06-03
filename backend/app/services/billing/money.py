"""Money helpers — the single source of truth for the paise invariant.

> **Hard invariant:** every monetary value stored or moved through the
> billing system is an **integer number of paise** (1 rupee = 100 paise).
> Never ``float`` for money. Rupee formatting happens only at the UI edge.

This mirrors the pharmacy catalogue, which already stores ``mrp_paise`` as
an integer. Epic E1 aligns the invoice/payment columns to the same unit.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def to_paise(rupees: float | int | str | Decimal) -> int:
    """Convert a rupee amount to integer paise with banker-safe rounding.

    Uses :class:`~decimal.Decimal` so values like ``78.75`` round exactly
    (``7875``) instead of riding binary-float error. Half-up rounding to the
    nearest paisa matches how a cashier would round a printed bill.

    Examples:
        >>> to_paise(1575)
        157500
        >>> to_paise(78.755)
        7876
    """
    cents = (Decimal(str(rupees)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cents)


def apply_pct(amount_paise: int, pct: float | int) -> int:
    """Return ``pct`` percent of an integer-paise amount, rounded to paise.

    Centralised so discount/GST maths stays in integer paise end-to-end.

        >>> apply_pct(10000, 5)   # 5% of ₹100.00
        500
    """
    value = (Decimal(amount_paise) * Decimal(str(pct)) / Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(value)
