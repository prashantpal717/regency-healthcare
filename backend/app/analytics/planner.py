"""SQL planner — turns a question into ONE grounded, in-scope SELECT.

Planning order (build plan §4 — the no-hallucination contract):

1. **Certified metric** (deterministic, works offline): if the question matches
   a certified metric in the semantic layer, run that metric's reviewed
   canonical SQL. This is the *trusted* path — the agent never invents a
   definition for a metric that has a certified one.
2. **Ad-hoc** (live LLM only): if no certified metric matches and a model is
   configured, the LLM generates SQL grounded in the domain schema (still
   gated by the validator). Such answers are flagged ``certified=False``.
3. **None** → honest "no data" (never a guess).

The certified path needs no LLM, so the whole pipeline runs with no key.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.analytics.domains import DomainConfig
from app.analytics.model_config import build_chat_model
from app.analytics.semantic import match_metrics
from app.config import settings

_SYSTEM = """\
You translate a business question into exactly ONE read-only SQL SELECT for a \
SQLite database. Rules:
- Output ONLY SQL, no prose, no code fences.
- SELECT only. Never INSERT/UPDATE/DELETE/DDL.
- Use ONLY these tables: {tables}.
- Multi-table questions are EXPECTED: join 2, 3 or more of these tables using \
exactly the join keys documented in the schema notes (never guess a key). \
Prefer one query with explicit JOINs over subqueries.
- If the question cannot be answered from these tables, output exactly: NO_QUERY
- Prefer aggregates (SUM/AVG/COUNT/GROUP BY) for leadership-level questions.

Schema:
{schema}
"""

# Cap on certified metrics executed for one question (bounds latency/rows).
_MAX_METRICS = 3


@dataclass(frozen=True)
class PlanItem:
    """One executable unit of a plan: a SELECT plus its provenance."""

    sql: str
    metric_key: str | None
    certified: bool


@dataclass(frozen=True)
class PlanResult:
    """Outcome of planning: one or more queries to run, with provenance.

    A single-domain question naming several certified metrics yields several
    items — that is how one ask aggregates across 3+ tables without a single
    mega-join. Convenience properties preserve the M3 single-query view.
    """

    items: list[PlanItem] = field(default_factory=list)

    @property
    def sql(self) -> str | None:
        return self.items[0].sql if self.items else None

    @property
    def metric_keys(self) -> list[str]:
        return [i.metric_key for i in self.items if i.metric_key]

    @property
    def certified(self) -> bool:
        return bool(self.items) and all(i.certified for i in self.items)


def has_llm() -> bool:
    """True when a live LLM key is configured (else only the certified path)."""
    return bool(settings.OPENAI_API_KEY)


def _extract_sql(text: str) -> str | None:
    """Strip fences/labels from a model reply; return None for NO_QUERY."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if "\n" in cleaned:
            first, rest = cleaned.split("\n", 1)
            if first.lower().strip() in ("sql", ""):
                cleaned = rest
    cleaned = cleaned.strip()
    if not cleaned or "NO_QUERY" in cleaned.upper():
        return None
    return cleaned


async def _llm_sql(domain: DomainConfig, question: str, error_hint: str | None) -> str | None:
    """Generate ad-hoc SQL via the configured chat model."""
    system = _SYSTEM.format(tables=", ".join(sorted(domain.tables)), schema=domain.schema_context)
    user = question
    if error_hint:
        user = f"{question}\n\nYour previous SQL failed: {error_hint}\nReturn corrected SQL only."
    model = build_chat_model()
    reply = await model.ainvoke([("system", system), ("human", user)])
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    return _extract_sql(content)


async def plan(
    domain: DomainConfig, question: str, *, error_hint: str | None = None
) -> PlanResult:
    """Plan a query for the question: certified metric first, then ad-hoc.

    ``error_hint`` is set only on a repair retry, which applies to ad-hoc SQL —
    the certified path is pre-validated and is not "repaired".
    """
    # 1. Certified metrics (skip on a repair pass, which targets ad-hoc SQL).
    #    ALL matched metrics run (capped), not just the top one — a question
    #    naming several metrics gets several grounded result sets.
    if not error_hint:
        matches = match_metrics(domain.key, question)[:_MAX_METRICS]
        if matches:
            # Pick the SQL form matching the live engine (SQLite vs Postgres) so
            # date/age functions don't break on prod Postgres.
            from app.analytics.execution import current_sqlglot_dialect

            dialect = current_sqlglot_dialect()
            return PlanResult(
                items=[
                    PlanItem(sql=m.sql_for(dialect), metric_key=m.key, certified=True)
                    for m in matches
                ]
            )

    # 2. Ad-hoc, live LLM only.
    if has_llm():
        try:
            sql = await _llm_sql(domain, question, error_hint)
        except Exception:  # noqa: BLE001 — any LLM/transport failure → no data
            return PlanResult()
        if sql:
            return PlanResult(items=[PlanItem(sql=sql, metric_key=None, certified=False)])

    # 3. Nothing safe to run.
    return PlanResult()
