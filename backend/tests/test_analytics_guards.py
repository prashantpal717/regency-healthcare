"""Unit tests for the fail-closed data-residency guard.

The guard's contract:
  - development / synthetic data → any known provider is fine (OpenAI dev key).
  - production against real (non-SQLite) data → only an in-region, allow-listed
    provider may run; OpenAI is structurally refused.

The test DB env defaults to ``APP_ENV=development`` (conftest), so the
production-strict cases monkeypatch ``APP_ENV=production``.
"""

from __future__ import annotations

import pytest

from app.analytics import guards
from app.analytics.errors import AnalyticsConfigError
from app.analytics.model_config import GEO_EXTERNAL, GEO_IN_REGION, ModelConfig

_OPENAI = ModelConfig(
    provider="openai", model="gpt-4o-mini", geography=GEO_EXTERNAL,
    region=None, allowed_for_real_data=False,
)
_BEDROCK = ModelConfig(
    provider="bedrock", model="anthropic.claude", geography=GEO_IN_REGION,
    region="ap-south-1", allowed_for_real_data=True,
)


@pytest.fixture
def _production(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate a production environment (strict residency enforcement)."""
    monkeypatch.setattr(guards.settings, "APP_ENV", "production", raising=False)
    monkeypatch.setattr(guards.settings, "ANALYTICS_SYNTHETIC_DATA", False, raising=False)


def test_sqlite_is_synthetic() -> None:
    assert guards.is_synthetic_database("sqlite+aiosqlite:///./regency.db") is True


@pytest.mark.usefixtures("_production")
def test_postgres_in_production_is_not_synthetic() -> None:
    assert guards.is_synthetic_database("postgresql+asyncpg://u:p@h/db") is False


def test_postgres_in_development_is_synthetic(monkeypatch: pytest.MonkeyPatch) -> None:
    # The MVP default: dev mode treats any DB as synthetic so the demo just works.
    monkeypatch.setattr(guards.settings, "APP_ENV", "development", raising=False)
    assert guards.is_synthetic_database("postgresql+asyncpg://u:p@h/db") is True


def test_openai_allowed_against_synthetic_sqlite() -> None:
    assert guards.assert_inference_allowed(_OPENAI, "sqlite+aiosqlite:///./regency.db") is _OPENAI


def test_openai_allowed_in_development(monkeypatch: pytest.MonkeyPatch) -> None:
    # MVP path: OpenAI + Postgres-in-dev is permitted (data is synthetic).
    monkeypatch.setattr(guards.settings, "APP_ENV", "development", raising=False)
    assert guards.assert_inference_allowed(_OPENAI, "postgresql+asyncpg://u:p@h/db") is _OPENAI


@pytest.mark.usefixtures("_production")
def test_openai_blocked_against_real_data_in_production() -> None:
    # The core safety guarantee: in production, OpenAI must never touch real data.
    with pytest.raises(AnalyticsConfigError):
        guards.assert_inference_allowed(_OPENAI, "postgresql+asyncpg://u:p@h/db")


@pytest.mark.usefixtures("_production")
def test_bedrock_allowed_against_real_data_in_production() -> None:
    assert guards.assert_inference_allowed(_BEDROCK, "postgresql+asyncpg://u:p@h/db") is _BEDROCK
