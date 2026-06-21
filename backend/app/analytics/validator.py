"""Query validator — the security + correctness gate before any SQL executes.

Two distinct jobs (build plan §2.4, borrowed from WrenAI + the appendix):

1. **Security** (this module): parse the generated SQL with ``sqlglot`` and
   enforce — exactly one statement, it must be a ``SELECT`` (no INSERT/UPDATE/
   DELETE/DDL/PRAGMA/ATTACH), and every referenced table must be in the
   calling domain's allow-list. A row ``LIMIT`` is injected if absent. This is
   the structural isolation boundary — a jailbroken agent cannot reach another
   domain's tables because the parse fails here, before execution.
2. **Correctness** (``app.analytics.execution`` — dry-run via EXPLAIN, with a
   one-shot error-repair loop in ``app.analytics.agent``).

Framework-agnostic; raises :class:`SQLValidationError` for callers to handle.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# Hard cap on rows any single analytics query may return. Injected as a LIMIT
# when the generated SQL omits one (keeps result sets — and the audit hash —
# bounded; the output filter caps again per role).
DEFAULT_MAX_ROWS = 1000


class SQLValidationError(ValueError):
    """Raised when generated SQL is not a safe, in-scope, single SELECT."""


@dataclass(frozen=True)
class ValidatedQuery:
    """A SELECT proven safe + in-scope, normalised with a row limit."""

    sql: str
    tables: list[str]


def validate_select(
    sql: str,
    allowed_tables: frozenset[str] | set[str],
    *,
    dialect: str = "sqlite",
    max_rows: int = DEFAULT_MAX_ROWS,
) -> ValidatedQuery:
    """Validate and normalise a generated SELECT against a domain allow-list.

    Args:
        sql: The LLM-generated SQL.
        allowed_tables: The domain's table allow-list (structural boundary).
        dialect: SQL dialect for parsing/rendering (``sqlite`` in MVP).
        max_rows: Row cap injected when the query has no LIMIT.

    Returns:
        :class:`ValidatedQuery` with normalised SQL and the tables it reads.

    Raises:
        SQLValidationError: Unparseable, multiple statements, not a SELECT, or
            references a table outside ``allowed_tables``.
    """
    if not sql or not sql.strip():
        raise SQLValidationError("empty SQL")

    try:
        parsed = sqlglot.parse(sql, read=dialect)
    except SqlglotError as exc:
        raise SQLValidationError(f"unparseable SQL: {exc}") from exc

    statements = [s for s in parsed if s is not None]
    if len(statements) != 1:
        raise SQLValidationError("exactly one statement is allowed")

    stmt = statements[0]
    if not isinstance(stmt, exp.Select):
        raise SQLValidationError(f"only SELECT is allowed, got {type(stmt).__name__}")

    # CTE names are local aliases, not real tables — exclude them from the check.
    cte_names = {c.alias_or_name.lower() for c in stmt.find_all(exp.CTE)}
    used: set[str] = set()
    for table in stmt.find_all(exp.Table):
        name = (table.name or "").lower()
        if name and name not in cte_names:
            used.add(name)

    allowed_lc = {t.lower() for t in allowed_tables}
    illegal = used - allowed_lc
    if illegal:
        raise SQLValidationError(
            f"query references tables outside this domain's allow-list: {sorted(illegal)}"
        )

    # Inject a row cap when the model didn't set one.
    if stmt.args.get("limit") is None:
        stmt = stmt.limit(max_rows)

    return ValidatedQuery(sql=stmt.sql(dialect=dialect), tables=sorted(used))
