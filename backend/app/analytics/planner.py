"""SQL planner — turns a question into ONE grounded, in-scope SELECT.

Two paths, mirroring the rest of the repo's AI layer (live vs. deterministic
offline demo):

- **Live** (``OPENAI_API_KEY`` set): the LLM generates SQL grounded in the
  domain's ``schema_context``, constrained to SELECT over the domain's tables,
  and returns ``NO_QUERY`` when the question can't be answered from them. This
  is the no-hallucination contract — the validator + execution enforce it.
- **Demo** (no key): a deterministic keyword→canned-SQL planner so the whole
  pipeline runs offline (CI, and a no-network demo). Returns ``None`` when no
  canned query matches (→ honest "no data" rather than a guess).
"""

from __future__ import annotations

from app.analytics.domains import DomainConfig
from app.analytics.model_config import build_chat_model
from app.config import settings

_SYSTEM = """\
You translate a business question into exactly ONE read-only SQL SELECT for a \
SQLite database. Rules:
- Output ONLY SQL, no prose, no code fences.
- SELECT only. Never INSERT/UPDATE/DELETE/DDL.
- Use ONLY these tables: {tables}.
- If the question cannot be answered from these tables, output exactly: NO_QUERY
- Prefer aggregates (SUM/AVG/COUNT/GROUP BY) for leadership-level questions.

Schema:
{schema}
"""


def has_llm() -> bool:
    """True when a live LLM key is configured (else the demo path is used)."""
    return bool(settings.OPENAI_API_KEY)


def _extract_sql(text: str) -> str | None:
    """Strip fences/labels from a model reply; return None for NO_QUERY."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        # remove ```sql ... ``` fences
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
    """Generate SQL via the configured chat model."""
    system = _SYSTEM.format(tables=", ".join(sorted(domain.tables)), schema=domain.schema_context)
    user = question
    if error_hint:
        user = f"{question}\n\nYour previous SQL failed: {error_hint}\nReturn corrected SQL only."
    model = build_chat_model()
    reply = await model.ainvoke([("system", system), ("human", user)])
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    return _extract_sql(content)


# Canned, in-scope SELECTs for the Operations demo path. Static literals (no
# interpolation of user input) and re-validated by validate_select before
# execution. Keyed by the keyword that selects them.
_OPS_METRIC_SQL = {
    "icu_occupancy": (
        "SELECT h.name_en AS branch, h.city AS city, "
        "m.value_current AS icu_occupancy_pct "
        "FROM operations_metrics m JOIN hospitals h ON h.id = m.hospital_id "
        "WHERE m.metric_type = 'icu_occupancy' ORDER BY m.value_current DESC"
    ),
    "bed_occupancy": (
        "SELECT h.name_en AS branch, h.city AS city, "
        "m.value_current AS bed_occupancy_pct "
        "FROM operations_metrics m JOIN hospitals h ON h.id = m.hospital_id "
        "WHERE m.metric_type = 'bed_occupancy' ORDER BY m.value_current DESC"
    ),
    "avg_wait_time": (
        "SELECT h.name_en AS branch, h.city AS city, "
        "m.value_current AS avg_wait_minutes "
        "FROM operations_metrics m JOIN hospitals h ON h.id = m.hospital_id "
        "WHERE m.metric_type = 'avg_wait_time' ORDER BY m.value_current DESC"
    ),
    "er_load": (
        "SELECT h.name_en AS branch, h.city AS city, m.value_current AS er_load_pct "
        "FROM operations_metrics m JOIN hospitals h ON h.id = m.hospital_id "
        "WHERE m.metric_type = 'er_load' ORDER BY m.value_current DESC"
    ),
}

_OPS_OPD_SQL = (
    "SELECT SUM(value_current) AS opd_patients_today "
    "FROM operations_metrics WHERE metric_type = 'opd_today'"
)
_OPS_SURGERY_SQL = (
    "SELECT SUM(value_current) AS surgeries_today "
    "FROM operations_metrics WHERE metric_type = 'surgery_today'"
)
_OPS_DEPT_SQL = (
    "SELECT department_name, load_percent FROM department_loads "
    "ORDER BY load_percent DESC LIMIT 5"
)
_OPS_ALERT_SQL = (
    "SELECT title, description, alert_level FROM ai_alerts "
    "WHERE is_active = 1 ORDER BY generated_at DESC"
)


def _demo_sql(domain: DomainConfig, question: str) -> str | None:
    """Deterministic offline planner for the Operations domain.

    Maps representative leadership questions to canned, in-scope SELECTs so the
    pipeline is fully runnable without an LLM. Unmatched questions return None
    → honest "no data".
    """
    if domain.key != "operations":
        return None
    q = question.lower()

    if "icu" in q:
        return _OPS_METRIC_SQL["icu_occupancy"]
    if "bed" in q or "occupanc" in q:
        return _OPS_METRIC_SQL["bed_occupancy"]
    if "opd" in q or "outpatient" in q:
        return _OPS_OPD_SQL
    if "surger" in q:
        return _OPS_SURGERY_SQL
    if "wait" in q:
        return _OPS_METRIC_SQL["avg_wait_time"]
    if "emergency" in q or "er load" in q or "er " in q:
        return _OPS_METRIC_SQL["er_load"]
    if "department" in q or "busiest" in q or "load" in q:
        return _OPS_DEPT_SQL
    if "alert" in q:
        return _OPS_ALERT_SQL
    return None


async def generate_sql(
    domain: DomainConfig, question: str, *, error_hint: str | None = None
) -> str | None:
    """Return a candidate SELECT for the question, or None if unanswerable."""
    if has_llm():
        try:
            return await _llm_sql(domain, question, error_hint)
        except Exception:  # noqa: BLE001 — any LLM/transport failure → offline demo
            return _demo_sql(domain, question)
    return _demo_sql(domain, question)
