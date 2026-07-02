"""Domain sub-agent — one scoped, read-only analytics agent per domain.

Ties the pieces together for a single domain: plan (one or more certified
metrics, or ad-hoc SQL) → validate each (security allow-list) → execute
read-only (EXPLAIN dry-run) → output-filter. A question naming several
certified metrics produces several :class:`MetricOutput`\\ s — this is how one
ask aggregates across 3+ tables without a single mega-join. On a
validation/execution error for an *ad-hoc* query it does ONE repair attempt
(feeding the structured error back to the planner — the WrenAI pattern);
certified metrics are pre-validated and are not repaired.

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
class MetricOutput:
    """One executed result set (one certified metric, or one ad-hoc query)."""

    metric_key: str | None
    sql: str
    tables: list[str]
    rows: list[dict[str, Any]]
    columns: list[str]
    certified: bool


@dataclass
class DomainResult:
    """Outcome of running one domain agent for a question."""

    domain: str
    outputs: list[MetricOutput] = field(default_factory=list)
    error: str | None = None            # set when NOTHING executed successfully
    blocked_sql: str | None = None      # the last rejected SQL, for the audit


async def run_domain_agent(domain_key: str, question: str, *, role: str) -> DomainResult:
    """Run the scoped agent for ``domain_key`` and return its result.

    Never raises for an unanswerable/invalid query — returns a
    :class:`DomainResult` with empty outputs (and ``error`` set when relevant)
    so the caller can record it and respond honestly with "no data".
    """
    domain = REGISTRY[domain_key]

    planned = await plan(domain, question)
    if not planned.items:
        return DomainResult(domain=domain_key)  # nothing to ask → no data

    outputs: list[MetricOutput] = []
    last_error: str | None = None
    blocked_sql: str | None = None
    # Validate/parse in the live engine's dialect (SQLite dev vs Postgres prod)
    # so dialect-specific SQL forms picked by the planner survive validation.
    dialect = current_sqlglot_dialect()

    for item in planned.items:
        sql = item.sql
        for attempt in range(2):  # initial try + one error-repair attempt (ad-hoc only)
            try:
                validated = validate_select(sql, domain.tables, dialect=dialect)
                rows, columns = await run_select(validated.sql)
                rows = filter_rows(rows, role=role, domain=domain_key)
                outputs.append(
                    MetricOutput(
                        metric_key=item.metric_key,
                        sql=validated.sql,
                        tables=validated.tables,
                        rows=rows,
                        columns=columns,
                        certified=item.certified,
                    )
                )
                break
            except (SQLValidationError, SQLAlchemyError) as exc:
                last_error = str(exc)
                blocked_sql = sql
                # Repair only ad-hoc SQL, and only when a live model can fix it.
                if attempt == 0 and not item.certified and has_llm():
                    repaired = await plan(domain, question, error_hint=last_error)
                    if repaired.items:
                        sql = repaired.items[0].sql
                        continue
                break  # this item failed; other items may still succeed

    return DomainResult(
        domain=domain_key,
        outputs=outputs,
        error=None if outputs else last_error,
        blocked_sql=blocked_sql if not outputs else None,
    )
