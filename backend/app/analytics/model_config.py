"""Model-config seam — the single place the active LLM is selected.

Why this exists
---------------
Section 3 of the build plan requires the analytics platform to be
**model-agnostic**, with no provider-specific logic anywhere except one
swappable config layer. This module is that layer. Every analytics LLM call
resolves its model through :func:`active_model_config` / :func:`build_chat_model`
— never by importing a provider SDK directly.

Two-substrate design
--------------------
- **MVP (dev):** ``provider="openai"`` — geography ``external`` (data leaves
  the region), permitted **only against synthetic data** (enforced by
  :mod:`app.analytics.guards`).
- **Production (P1):** ``provider="bedrock"``, region ``ap-south-1`` —
  geography ``in_region``, permitted against real data.

The :class:`ModelConfig` carries **endpoint geography as a first-class
attribute** (Phase 1 §8): on Bedrock the newest models default to global
cross-region inference, which would violate strict residency — so geography,
not just the model name, is what the guard reasons about.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import settings

# Providers this build knows how to construct. Membership here is a sanity
# check; permission to run against REAL data is a separate, stricter list
# (``settings.analytics_real_data_providers_list``).
KNOWN_PROVIDERS: frozenset[str] = frozenset({"openai", "bedrock"})

# Endpoint-geography labels (Phase 1 §8). ``in_region`` is the only value that
# satisfies strict data residency for real data.
GEO_EXTERNAL = "external"          # e.g. OpenAI — leaves the AWS region entirely
GEO_IN_REGION = "in_region"        # e.g. Bedrock regional endpoint, ap-south-1
GEO_CROSS_REGION = "cross_region"  # e.g. Bedrock global CRIS — routes across regions


@dataclass(frozen=True)
class ModelConfig:
    """Immutable description of the active analytics model.

    Attributes:
        provider: One of :data:`KNOWN_PROVIDERS`.
        model: Provider-specific model id (e.g. ``gpt-4o-mini``).
        geography: One of :data:`GEO_EXTERNAL` / :data:`GEO_IN_REGION` /
            :data:`GEO_CROSS_REGION`.
        region: AWS region for in-region providers, else ``None``.
        allowed_for_real_data: True only when this config may process
            non-synthetic data. Derived from the provider allow-list AND the
            geography (an in-region-listed provider on a cross-region endpoint
            is still not real-data-safe).
    """

    provider: str
    model: str
    geography: str
    region: str | None
    allowed_for_real_data: bool


def active_model_config() -> ModelConfig:
    """Resolve the active :class:`ModelConfig` from settings.

    This does not construct an SDK client (see :func:`build_chat_model`); it
    only describes what *would* be used, so health checks and the fail-closed
    guard can reason about provider + geography without paying init cost.
    """
    provider = settings.ANALYTICS_LLM_PROVIDER.strip().lower()
    real_data_providers = settings.analytics_real_data_providers_list

    if provider == "bedrock":
        # P1 will wire the actual Bedrock endpoint. We assume the *regional*
        # (in-region) endpoint here; a global/CRIS endpoint would be modelled
        # as GEO_CROSS_REGION and would NOT be real-data-safe.
        geography = GEO_IN_REGION
        region: str | None = settings.ANALYTICS_BEDROCK_REGION
    else:
        # OpenAI (and any other external provider) — data leaves the region.
        geography = GEO_EXTERNAL
        region = None

    allowed_for_real_data = provider in real_data_providers and geography == GEO_IN_REGION

    return ModelConfig(
        provider=provider,
        model=settings.analytics_model,
        geography=geography,
        region=region,
        allowed_for_real_data=allowed_for_real_data,
    )


def build_chat_model(cfg: ModelConfig | None = None) -> Any:
    """Construct the LangChain chat model for the active provider.

    Lazy provider imports keep startup cheap and avoid importing an SDK that
    isn't in use. M1 wires only the OpenAI path; the Bedrock path is raised as
    ``NotImplementedError`` until P1 so the seam is explicit, not silently
    missing.

    Args:
        cfg: Optional pre-resolved config; defaults to :func:`active_model_config`.

    Raises:
        NotImplementedError: Bedrock requested before P1 wires it.
        ValueError: Unknown provider configured.
    """
    cfg = cfg or active_model_config()

    if cfg.provider == "openai":
        from langchain_openai import ChatOpenAI
        from pydantic import SecretStr

        api_key = SecretStr(settings.OPENAI_API_KEY) if settings.OPENAI_API_KEY else None
        return ChatOpenAI(model=cfg.model, api_key=api_key)

    if cfg.provider == "bedrock":
        raise NotImplementedError(
            "Bedrock (ap-south-1) inference is wired in production phase P1; "
            "the MVP runs on the OpenAI provider against synthetic data only."
        )

    raise ValueError(f"Unknown analytics provider: {cfg.provider!r}")
