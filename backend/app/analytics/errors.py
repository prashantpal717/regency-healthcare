"""Domain errors for the AI Analytics platform.

These are framework-agnostic exceptions (no FastAPI imports) per the services
``CLAUDE.md`` invariant — the router maps them to HTTP status codes.
"""

from __future__ import annotations


class AnalyticsConfigError(RuntimeError):
    """Raised when the analytics runtime is configured unsafely.

    The canonical case: a provider that is not allow-listed for real data
    (e.g. OpenAI) is pointed at a non-synthetic database. The guard raises
    this rather than degrading silently — data residency is fail-closed.
    """


class AnalyticsGuardrailError(ValueError):
    """Raised when a request is rejected by the guardrail gateway.

    Examples: a prompt-injection attempt, or a question for a domain the
    caller's role is not permitted to query. Distinct from a *no-data*
    outcome, which is a normal (non-error) answer.
    """
