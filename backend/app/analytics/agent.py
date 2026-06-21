"""Domain sub-agent — one scoped, read-only analytics agent per domain.

Ties the pieces together for a single domain: plan SQL → validate (security
allow-list) → execute read-only (with EXPLAIN dry-run) → output-filter. On a
validation/execution error it does ONE repair attempt (feeding the structured
error back to the planner — the WrenAI pattern) before giving up with no data.

The agent is scoped entirely by its :class:`DomainConfig`: the validator only
permits that domain's tables, so even a mis-generated or adversarial query
cannot reach another domain's data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.analytics.domains import REGISTRY
from app.analytics.execution import run_select
from app.analytics.output_filter import filter_rows
from app.analytics.planner import generate_sql, has_llm
from app.analytics.validator import SQLValidationError, validate_select


@dataclass
class DomainResult:
    """Outcome of running one domain agent for a question."""

    domain: str
    sql: str | None = None              # the (last) SQL considered, for audit
    tables: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    error: str | None = None            # validation/execution error, if any


async def run_domain_agent(domain_key: str, question: str, *, role: str) -> DomainResult:
    """Run the scoped agent for ``domain_key`` and return its result.

    Never raises for an unanswerable/invalid query — returns a
    :class:`DomainResult` with empty rows (and ``error`` set when relevant) so
    the caller can record it and respond honestly with "no data".
    """
    domain = REGISTRY[domain_key]

    sql = await generate_sql(domain, question)
    if not sql:
        return DomainResult(domain=domain_key)  # nothing to ask → no data

    last_error: str | None = None
    for attempt in range(2):  # initial try + one error-repair attempt
        try:
            validated = validate_select(sql, domain.tables)
            rows, columns = await run_select(validated.sql)
            rows = filter_rows(rows, role=role, domain=domain_key)
            return DomainResult(
                domain=domain_key,
                sql=validated.sql,
                tables=validated.tables,
                rows=rows,
                columns=columns,
            )
        except (SQLValidationError, SQLAlchemyError) as exc:
            last_error = str(exc)
            # Repair only when there's a live model to correct the SQL.
            if attempt == 0 and has_llm():
                repaired = await generate_sql(domain, question, error_hint=last_error)
                if repaired:
                    sql = repaired
                    continue
            return DomainResult(domain=domain_key, sql=sql, error=last_error)

    return DomainResult(domain=domain_key, sql=sql, error=last_error)
