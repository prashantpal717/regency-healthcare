"""Output filter — last gate before results reach the synthesiser.

Two jobs (build plan §6.1 #7):

1. **Aggregate-first cap** — bound how many rows cross into the (DB-blind)
   answer layer.
2. **Role-based redaction** — for aggregate-only roles (everyone, in the MVP),
   redact any column the domain has marked sensitive (``DomainConfig.sensitive_columns``).
   This is defence-in-depth for the ad-hoc/LLM path: certified metrics are
   already aggregate, but a free-form query that surfaced a name/PAN/salary
   column would have those values masked here before they ever reach the model
   or the user.

This is the single chokepoint, so the policy lives in one place.
"""

from __future__ import annotations

from typing import Any

from app.analytics.domains import REGISTRY

# Aggregate-first cap for what crosses into the synthesiser/answer.
MAX_RESULT_ROWS = 200

# Roles permitted to see raw (unredacted) sensitive columns via analytics. In
# the MVP the analytics surface is aggregate-only for EVERY role, so this is
# empty; a future audited role could be added here without touching agents.
RAW_PII_ROLES: frozenset[str] = frozenset()

_REDACTED = "[redacted]"


def filter_rows(
    rows: list[dict[str, Any]],
    *,
    role: str,
    domain: str,
    max_rows: int = MAX_RESULT_ROWS,
) -> list[dict[str, Any]]:
    """Cap rows and redact domain-sensitive columns for aggregate-only roles.

    Args:
        rows: Raw query rows (JSON-safe) from :func:`app.analytics.execution.run_select`.
        role: Caller's role — roles in :data:`RAW_PII_ROLES` skip redaction.
        domain: Domain that produced the rows — selects the sensitive-column set.
        max_rows: Hard cap on rows returned to the answer layer.

    Returns:
        The capped (and, when applicable, redacted) rows.
    """
    capped = rows[:max_rows]
    if role in RAW_PII_ROLES:
        return capped

    cfg = REGISTRY.get(domain)
    sensitive = cfg.sensitive_columns if cfg else frozenset()
    if not sensitive:
        return capped

    return [
        {col: (_REDACTED if col.lower() in sensitive else val) for col, val in row.items()}
        for row in capped
    ]
