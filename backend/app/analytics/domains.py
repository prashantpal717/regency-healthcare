"""Domain registry — per-domain scope + grounding for the analytics agents.

Each :class:`DomainConfig` defines:

- ``tables`` — the **allow-list** that is the structural isolation boundary.
  The query validator (``app.analytics.validator``) rejects any generated SQL
  that references a table outside this set, so a jailbroken agent is
  *structurally* unable to read another domain's data (decision: app-layer
  allow-list, build plan §3.1).
- ``schema_context`` — a compact, hand-curated description of the allowed
  tables fed to the LLM to ground SQL generation (so it doesn't guess columns).
- ``keywords`` — lightweight signals for routing a question to a domain
  (M2 registers one domain; richer routing/planning arrives in M4/M5).

M2 registers **Operations** only — the lowest-sensitivity pilot domain
(aggregate operational metrics, no PHI). M4 adds Billing and HR.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DomainConfig:
    """Immutable scope + grounding config for one analytics domain."""

    key: str
    label_en: str
    label_hi: str
    tables: frozenset[str]
    schema_context: str
    keywords: tuple[str, ...]


# Curated schema grounding for Operations. Describes ONLY the allow-listed
# tables and the real ``metric_type`` values seeded in the system, so the model
# generates correct SQLite SELECTs without inventing columns or values.
_OPERATIONS_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables.

operations_metrics(hospital_id, metric_type, value_current, value_total, unit,
    trend_direction, trend_value, alert_level, recorded_at)
  - One row per (hospital_id, metric_type). value_current is the numeric value.
  - metric_type is exactly one of:
      'bed_occupancy'  (percent),     'icu_occupancy' (percent),
      'opd_today'      (patient count),'surgery_today' (case count),
      'avg_wait_time'  (minutes),     'er_load'       (percent).

department_loads(hospital_id, department_name, load_percent, recorded_at)
  - Per-department load percent. department_name examples: 'Cardiology',
    'Neurology', 'Orthopedics', 'General Medicine', 'Emergency', 'Oncology',
    'Gynecology'.

ai_alerts(hospital_id, alert_level, title, description, is_active,
    generated_at, resolved_at)
  - Operational alerts. alert_level in 'ok','warn','critical'.

hospitals(id, name_en, city, total_beds, icu_beds)
  - Branch reference. Join operations_metrics.hospital_id = hospitals.id.
    city is one of 'Kanpur', 'Lucknow', 'Gorakhpur'.

Notes: this is aggregate operational data only — there are no patient rows.
Join hospitals to label a branch by name or city.
"""

OPERATIONS = DomainConfig(
    key="operations",
    label_en="Operations",
    label_hi="संचालन",
    tables=frozenset({"operations_metrics", "department_loads", "ai_alerts", "hospitals"}),
    schema_context=_OPERATIONS_SCHEMA,
    keywords=(
        "occupancy", "bed", "icu", "opd", "outpatient", "surger", "wait",
        "emergency", "er load", "department", "load", "busiest", "alert",
        "operation", "throughput", "ward",
    ),
)

#: Active domain registry. M2 = Operations only; M4 extends this.
REGISTRY: dict[str, DomainConfig] = {OPERATIONS.key: OPERATIONS}
