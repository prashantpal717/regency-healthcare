"""Unit tests for the analytics model-config seam.

Pure-function tests (no DB / no app boot). They pin the two-substrate
contract: OpenAI = external geography, not real-data-safe; Bedrock =
in-region, real-data-safe.
"""

from __future__ import annotations

import pytest

from app.analytics import model_config as mc


def _cfg(monkeypatch: pytest.MonkeyPatch, provider: str) -> mc.ModelConfig:
    monkeypatch.setattr(mc.settings, "ANALYTICS_LLM_PROVIDER", provider, raising=False)
    return mc.active_model_config()


def test_openai_is_external_and_not_real_data_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _cfg(monkeypatch, "openai")
    assert cfg.provider == "openai"
    assert cfg.geography == mc.GEO_EXTERNAL
    assert cfg.region is None
    assert cfg.allowed_for_real_data is False


def test_bedrock_is_in_region_and_real_data_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _cfg(monkeypatch, "bedrock")
    assert cfg.provider == "bedrock"
    assert cfg.geography == mc.GEO_IN_REGION
    assert cfg.region == mc.settings.ANALYTICS_BEDROCK_REGION
    assert cfg.allowed_for_real_data is True


def test_model_defaults_to_openai_model_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mc.settings, "ANALYTICS_LLM_MODEL", "", raising=False)
    cfg = _cfg(monkeypatch, "openai")
    assert cfg.model == mc.settings.OPENAI_MODEL


def test_build_chat_model_rejects_bedrock_until_p1(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _cfg(monkeypatch, "bedrock")
    with pytest.raises(NotImplementedError):
        mc.build_chat_model(cfg)
