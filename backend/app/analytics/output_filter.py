"""Output filter — last gate before results reach the synthesiser.

Enforces aggregate-by-default and (from M4) redacts/aggregates columns the
caller's role may not see. In M2 the only registered domain is Operations,
which is aggregate, non-PII data, so the filter just enforces a row cap — but
it is wired in now as the single chokepoint so M4 can add role-based redaction
in one place rather than retrofitting it across agents.
"""

from __future__ import annotations

from typing import Any

# Aggregate-first cap for what crosses into the (DB-blind) synthesiser/answer.
MAX_RESULT_ROWS = 200


def filter_rows(
    rows: list[dict[str, Any]],
    *,
    role: str,
    domain: str,
    max_rows: int = MAX_RESULT_ROWS,
) -> list[dict[str, Any]]:
    """Apply role/domain output policy and cap rows.

    Args:
        rows: Raw query rows (JSON-safe) from :func:`app.analytics.execution.run_select`.
        role: Caller's role — drives redaction in M4+.
        domain: Domain that produced the rows — drives per-domain policy in M4+.
        max_rows: Hard cap on rows returned to the answer layer.

    Returns:
        The filtered, capped rows. (M2: cap only; Operations is non-PII.)
    """
    # TODO(prashant): M4 — per-role column redaction + aggregate-only enforcement
    # for the Billing/HR domains once they are registered.
    return rows[:max_rows]
