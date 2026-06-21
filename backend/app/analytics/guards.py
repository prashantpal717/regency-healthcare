"""Fail-closed data-residency guard for the analytics platform.

This is the code-level enforcement of Section 2's principle: a provider that
is not allow-listed for real, in-region inference must be **structurally
incapable** of touching real data — not merely told not to in a prompt.

The rule (intentionally simple, so it is auditable):

    - Synthetic / development data (local SQLite, ``APP_ENV=development``, or
      an explicit ``ANALYTICS_SYNTHETIC_DATA`` flag) → any KNOWN provider is
      fine, including the OpenAI dev key. This is the MVP path.
    - Real production data (``APP_ENV != development`` against a non-SQLite
      DB) → the active model config MUST be allowed for real data (in-region,
      allow-listed provider). Otherwise raise — fail closed.

The guard is called before any analytics inference runs. It is deliberately
conservative: if it cannot prove a database is synthetic, it treats it as
real and demands an in-region provider.
"""

from __future__ import annotations

from app.analytics.errors import AnalyticsConfigError
from app.analytics.model_config import ModelConfig, active_model_config
from app.config import settings


def is_synthetic_database(database_url: str) -> bool:
    """Return True when inference against this DB may use any KNOWN provider.

    True when ANY of:
      - ``APP_ENV == "development"`` — the MVP default, where all data is
        seeded/synthetic (so the demo works out-of-the-box on SQLite *or*
        a local Postgres without extra config);
      - ``ANALYTICS_SYNTHETIC_DATA`` is explicitly set (e.g. a seeded staging
        Postgres, or CI);
      - the database is local SQLite.

    Production (``APP_ENV != "development"``) against a non-SQLite database is
    treated as REAL → the residency guard then requires an in-region,
    allow-listed provider (fail-closed). Treating "unknown" as "real" is the
    safe default.
    """
    if settings.is_development or settings.ANALYTICS_SYNTHETIC_DATA:
        return True
    return database_url.strip().lower().startswith("sqlite")


def assert_inference_allowed(
    cfg: ModelConfig | None = None,
    database_url: str | None = None,
) -> ModelConfig:
    """Raise :class:`AnalyticsConfigError` if the current config is unsafe.

    Args:
        cfg: Active model config; defaults to :func:`active_model_config`.
        database_url: DB URL to classify; defaults to ``settings.DATABASE_URL``.

    Returns:
        The validated :class:`ModelConfig` (so callers can use it inline).

    Raises:
        AnalyticsConfigError: A non-real-data-safe provider (e.g. OpenAI) is
            pointed at a non-synthetic database.
    """
    cfg = cfg or active_model_config()
    database_url = database_url if database_url is not None else settings.DATABASE_URL

    if is_synthetic_database(database_url):
        return cfg  # synthetic data — OpenAI dev key is acceptable

    if not cfg.allowed_for_real_data:
        raise AnalyticsConfigError(
            "Refusing to run analytics inference against real (non-synthetic) "
            f"data with provider={cfg.provider!r} geography={cfg.geography!r}. "
            "Real data requires an in-region, allow-listed provider "
            f"(allowed: {settings.analytics_real_data_providers_list}). "
            "Set ANALYTICS_LLM_PROVIDER=bedrock for production, or "
            "ANALYTICS_SYNTHETIC_DATA=true (or APP_ENV=development) for a "
            "synthetic-data demo."
        )

    return cfg
