"""Certified semantic layer — load + match reviewed metric definitions.

The semantic layer is the no-hallucination backbone (build plan §4): per-domain
YAML files (``backend/semantic/<domain>.yml``) define **certified** metrics, each
with a reviewed canonical SQL and bilingual labels. The analytics agent prefers
these over free-form SQL generation, so trusted answers are deterministic and
repeatable.

Integrity at load time
----------------------
Each metric's ``sql`` is re-validated through :func:`app.analytics.validator.validate_select`
against its domain's table allow-list. A metric that is not a single read-only
SELECT, or that references a table outside the domain, is **excluded** (logged),
so a certified metric is structurally incapable of reaching another domain's
data — the same guarantee the runtime validator gives ad-hoc queries.

Loaded once and cached (the files are small and change only via PR review).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import structlog
import yaml

from app.analytics.domains import REGISTRY
from app.analytics.validator import SQLValidationError, validate_select

log = structlog.get_logger()

# backend/app/analytics/semantic.py → parents[2] == backend/
_SEMANTIC_DIR = Path(__file__).resolve().parents[2] / "semantic"


@dataclass(frozen=True)
class Metric:
    """A certified, reviewed metric definition (one row of the semantic layer)."""

    key: str
    domain: str
    label_en: str
    label_hi: str
    description: str
    unit: str
    grain: tuple[str, ...]
    tables: tuple[str, ...]
    aliases: tuple[str, ...]
    sql: str
    owner: str
    approved_by: str
    version: int
    status: str
    #: Optional Postgres-dialect form of ``sql``. When set, it is used on a
    #: Postgres engine; ``sql`` is the portable/SQLite form used everywhere else.
    #: This keeps a metric runnable on both dev (SQLite) and prod (Postgres)
    #: without dialect-specific functions (julianday/date('now')) breaking it.
    sql_postgres: str = ""

    def sql_for(self, dialect: str) -> str:
        """Return the SQL form for the given sqlglot dialect name."""
        if dialect == "postgres" and self.sql_postgres:
            return self.sql_postgres
        return self.sql


def _coerce_metric(domain: str, raw: dict[str, Any]) -> Metric:
    return Metric(
        key=str(raw["key"]),
        domain=domain,
        label_en=str(raw.get("label_en", raw["key"])),
        label_hi=str(raw.get("label_hi", raw.get("label_en", raw["key"]))),
        description=str(raw.get("description", "")),
        unit=str(raw.get("unit", "")),
        grain=tuple(raw.get("grain", []) or []),
        tables=tuple(raw.get("tables", []) or []),
        aliases=tuple(a.lower() for a in (raw.get("aliases", []) or [])),
        sql=" ".join(str(raw["sql"]).split()),  # normalise whitespace
        owner=str(raw.get("owner", "")),
        approved_by=str(raw.get("approved_by", "")),
        version=int(raw.get("version", 1)),
        status=str(raw.get("status", "draft")),
        sql_postgres=" ".join(str(raw.get("sql_postgres", "")).split()),
    )


@lru_cache(maxsize=1)
def load_metrics() -> dict[str, dict[str, Metric]]:
    """Load + validate all certified metrics, keyed by domain → metric key.

    Only ``status == 'certified'`` metrics whose SQL passes the domain
    allow-list validator are returned. Invalid/draft metrics are skipped with a
    warning rather than crashing startup.
    """
    out: dict[str, dict[str, Metric]] = {}
    if not _SEMANTIC_DIR.is_dir():
        log.warning("semantic_dir_missing", path=str(_SEMANTIC_DIR))
        return out

    for path in sorted(_SEMANTIC_DIR.glob("*.yml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            log.warning("semantic_file_unparseable", file=path.name, error=str(exc))
            continue

        domain = str(doc.get("domain", path.stem))
        domain_cfg = REGISTRY.get(domain)
        if domain_cfg is None:
            log.warning("semantic_unknown_domain", file=path.name, domain=domain)
            continue

        for raw in doc.get("metrics", []) or []:
            metric = _coerce_metric(domain, raw)
            if metric.status != "certified":
                continue
            # Integrity: every shipped form (portable + optional Postgres) must
            # be a SELECT within the domain's allow-list, parsed in its own
            # dialect. This keeps a certified metric structurally in-scope on
            # whichever engine actually runs it.
            try:
                validate_select(metric.sql, domain_cfg.tables, dialect="sqlite")
                if metric.sql_postgres:
                    validate_select(metric.sql_postgres, domain_cfg.tables, dialect="postgres")
            except SQLValidationError as exc:
                log.warning(
                    "semantic_metric_invalid", domain=domain, metric=metric.key, error=str(exc)
                )
                continue
            out.setdefault(domain, {})[metric.key] = metric

    return out


def get_metrics(domain: str) -> list[Metric]:
    """Return all certified metrics for a domain (empty if none)."""
    return list(load_metrics().get(domain, {}).values())


def get_metric(domain: str, key: str) -> Metric | None:
    """Return one certified metric by key, or None."""
    return load_metrics().get(domain, {}).get(key)


def match_metrics(domain: str, question: str) -> list[Metric]:
    """Return certified metrics whose aliases appear in the question.

    Deterministic alias matching (works offline), strongest match first, with
    a shadow filter: a weaker metric whose matched alias is *contained inside*
    a stronger metric's matched alias is dropped — "icu occupancy" must not
    also pull in the bed metric via its generic "occupancy" alias. A question
    naming several metrics ("bed occupancy and icu occupancy") returns all of
    them, which is how a single-domain ask can aggregate across 3+ tables.
    """
    q = question.lower()
    hits: list[tuple[str, Metric]] = []
    for metric in get_metrics(domain):
        best = ""
        for alias in metric.aliases:
            if alias in q and len(alias) > len(best):
                best = alias
        if best:
            hits.append((best, metric))
    hits.sort(key=lambda pair: len(pair[0]), reverse=True)

    selected: list[tuple[str, Metric]] = []
    for alias, metric in hits:
        if any(alias != kept and alias in kept for kept, _ in selected):
            continue  # shadowed by a more specific phrase already claimed
        selected.append((alias, metric))
    return [metric for _, metric in selected]
