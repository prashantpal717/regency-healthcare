"""Domain sub-agent — one scoped, read-only analytics agent per domain.

Ties the pieces together for a single domain: plan (certified metric or ad-hoc
SQL) → validate (security allow-list) → execute read-only (EXPLAIN dry-run) →
output-filter. On a validation/execution error for an *ad-hoc* query it does ONE
repair attempt (feeding the structured error back to the planner — the WrenAI
pattern); a certified metric is pre-validated and is not repaired.

The agent is scoped entirely by its :class:`DomainConfig`: the validator only
permits that domain's tables, so even a mis-generated or adversarial query
cannot reach another domain's data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.analytics.domains import REGISTRY
from app.analytics.execution import current_sqlglot_dialect, run_select
from app.analytics.output_filter import filter_rows
from app.analytics.planner import has_llm, plan
from app.analytics.validator import SQLValidationError, validate_select


@dataclass
class DomainResult:
    """Outcome of running one domain agent for a question."""

    domain: str
    sql: str | None = None              # the (last) SQL considered, for audit
    tables: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    metric_keys: list[str] = field(default_factory=list)  # certified metrics used
    certified: bool = False             # True when answered from certified SQL
    error: str | None = None            # validation/execution error, if any


async def run_domain_agent(domain_key: str, question: str, *, role: str) -> DomainResult:
    """Run the scoped agent for ``domain_key`` and return its result.

    Never raises for an unanswerable/invalid query — returns a
    :class:`DomainResult` with empty rows (and ``error`` set when relevant) so
    the caller can record it and respond honestly with "no data".
    """
    domain = REGISTRY[domain_key]

    planned = await plan(domain, question)
    if not planned.sql:
        return DomainResult(domain=domain_key)  # nothing to ask → no data

    sql = planned.sql
    dialect = current_sqlglot_dialect()
    last_error: str | None = None
    for attempt in range(2):  # initial try + one error-repair attempt (ad-hoc only)
        try:
            validated = validate_select(sql, domain.tables, dialect=dialect)
            rows, columns = await run_select(validated.sql)
            rows = filter_rows(rows, role=role, domain=domain_key)
            return DomainResult(
                domain=domain_key,
                sql=validated.sql,
                tables=validated.tables,
                rows=rows,
                columns=columns,
                metric_keys=planned.metric_keys,
                certified=planned.certified,
            )
        except (SQLValidationError, SQLAlchemyError) as exc:
            last_error = str(exc)
            # Repair only ad-hoc SQL, and only when a live model can correct it.
            if attempt == 0 and not planned.certified and has_llm():
                repaired = await plan(domain, question, error_hint=last_error)
                if repaired.sql:
                    sql = repaired.sql
                    continue
            return DomainResult(domain=domain_key, sql=sql, error=last_error)

    return DomainResult(domain=domain_key, sql=sql, error=last_error)
