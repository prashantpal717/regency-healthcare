"""Read-only execution of validated analytics SELECTs + result hashing.

Runs an already-validated SELECT on a dedicated connection that is forced
read-only (``PRAGMA query_only=ON`` on SQLite — the MVP's app-layer
enforcement; production replaces this with per-domain read-only Postgres
roles, build plan §3.2). Before fetching data it does a **dry-run via
EXPLAIN** (the correctness check) so a query that parses but cannot bind
(bad column, etc.) fails cleanly and can be repaired.

Values are serialised to JSON-safe primitives so results can be hashed
(``result_hash``) for the audit trail without persisting raw values.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.analytics.validator import DEFAULT_MAX_ROWS
from app.database import engine


def current_sqlglot_dialect() -> str:
    """Map the live engine to a sqlglot/validator dialect name.

    Certified metric SQL ships with a portable/SQLite form plus an optional
    Postgres form; the planner and validator use this to pick + parse the right
    one so the same metric runs on SQLite (dev/tests) and Postgres (prod).
    """
    return "postgres" if engine.dialect.name in ("postgresql", "postgres") else "sqlite"


def _to_jsonable(value: Any) -> Any:
    """Coerce a DB value into a JSON-serialisable primitive."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


async def run_select(
    sql: str, *, max_rows: int = DEFAULT_MAX_ROWS
) -> tuple[list[dict[str, Any]], list[str]]:
    """Execute a validated SELECT read-only and return (rows, columns).

    Args:
        sql: A SELECT already vetted by :func:`app.analytics.validator.validate_select`.
        max_rows: Hard fetch cap (defence-in-depth alongside the SQL LIMIT).

    Returns:
        ``(rows, columns)`` — rows are dicts of JSON-safe values.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: If the dry-run or execution fails (the
            caller's repair loop turns this into a structured retry / no-data).
    """
    is_sqlite = engine.dialect.name == "sqlite"
    async with engine.connect() as conn:
        if is_sqlite:
            # App-layer read-only enforcement for the MVP. No-op on Postgres,
            # where a per-domain read-only ROLE provides this in production.
            # query_only is CONNECTION-scoped and this connection returns to the
            # pool, so it must be reset in `finally` — otherwise a later write
            # (e.g. the audit insert) on the reused connection fails readonly.
            await conn.exec_driver_sql("PRAGMA query_only=ON")
        try:
            # Dry-run: EXPLAIN prepares/plans the statement without returning
            # data, surfacing bind errors before we execute. The SQL is already
            # validated (SELECT-only + table allow-list) by validate_select.
            await conn.exec_driver_sql(f"EXPLAIN {sql}")  # noqa: S608 — sql is validator-vetted

            result = await conn.exec_driver_sql(sql)
            columns = list(result.keys())
            raw = result.fetchmany(max_rows)
        finally:
            if is_sqlite:
                await conn.exec_driver_sql("PRAGMA query_only=OFF")

    rows = [
        {col: _to_jsonable(val) for col, val in zip(columns, record, strict=True)}
        for record in raw
    ]
    return rows, columns


def result_hash(rows: list[dict[str, Any]]) -> str:
    """Return a stable SHA-256 of the result set for the audit trail.

    Proves *what* was returned for a query without storing the (potentially
    sensitive) values themselves.
    """
    payload = json.dumps(rows, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
