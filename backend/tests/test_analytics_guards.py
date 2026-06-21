"""Unit tests for the fail-closed data-residency guard.

This is the test that backs the pitch's core safety claim: OpenAI can run
against synthetic SQLite, but is *structurally* refused against real
(non-synthetic) data — only an in-region provider may touch real data.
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


def test_sqlite_is_synthetic() -> None:
    assert guards.is_synthetic_database("sqlite+aiosqlite:///./regency.db") is True


def test_postgres_is_not_synthetic() -> None:
    assert guards.is_synthetic_database("postgresql+asyncpg://u:p@h/db") is False


def test_openai_allowed_against_synthetic_sqlite() -> None:
    # MVP path: OpenAI + synthetic data → permitted.
    assert guards.assert_inference_allowed(_OPENAI, "sqlite+aiosqlite:///./regency.db") is _OPENAI


def test_openai_blocked_against_real_postgres() -> None:
    # The core safety guarantee: OpenAI must never touch real data.
    with pytest.raises(AnalyticsConfigError):
        guards.assert_inference_allowed(_OPENAI, "postgresql+asyncpg://u:p@h/db")


def test_bedrock_allowed_against_real_postgres() -> None:
    # Production path: in-region provider + real data → permitted.
    assert guards.assert_inference_allowed(_BEDROCK, "postgresql+asyncpg://u:p@h/db") is _BEDROCK
