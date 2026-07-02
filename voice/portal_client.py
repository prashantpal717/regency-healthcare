"""Best-effort reporter from the Aria-Voice sidecar to the healthcare portal.

The voicebot runs as a separate local process (Pipecat event loop). It owns no
database; instead it POSTs each call's lifecycle and transcript to the portal's
internal ``/api/voice/*`` ingest endpoints, which persist them and fan them out
to the Command Centre dashboard.

Design contract:
    EVERY function here is fire-and-forget and MUST NOT raise into the call
    path. A slow or down portal can never stall or break a live call — the
    voice loop is latency-critical (see the project's latency work). Failures
    are logged and swallowed; the short HTTP timeout caps the worst case.

Auth: the shared secret in ``VOICE_INGEST_SECRET`` is sent as the
``X-Voice-Ingest-Secret`` header (the portal compares it with
``hmac.compare_digest``). Both processes read it from the same ``.env``.
"""

from __future__ import annotations

import os
from typing import Any, Optional

import aiohttp
from loguru import logger

# Kept short on purpose: reporting is observability, never on the critical path.
_TIMEOUT_SECS = 2.0


# Resolved per call, not at import: ``server.py`` imports this module before
# ``bot.py`` runs ``load_dotenv()``, so reading these at import time would
# capture them before ``voice/.env`` is loaded — silently disabling call
# logging. Reading on each call is order-independent and negligibly cheap (this
# is the observability path, never the latency-critical audio loop).
def _portal_base_url() -> str:
    return os.getenv("PORTAL_BASE_URL", "http://localhost:8000").rstrip("/")


def _ingest_secret() -> str:
    return os.getenv("VOICE_INGEST_SECRET", "")


def _enabled() -> bool:
    """Reporting is only attempted when a shared secret is configured."""
    if not _ingest_secret():
        logger.warning(
            "VOICE_INGEST_SECRET unset — call logging to the portal is disabled"
        )
        return False
    return True


async def _post(path: str, payload: dict[str, Any]) -> Optional[dict]:
    """POST JSON to the portal, swallowing every error. Returns the JSON body
    on success, else ``None``."""
    if not _enabled():
        return None
    url = f"{_portal_base_url()}{path}"
    headers = {"X-Voice-Ingest-Secret": _ingest_secret()}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=_TIMEOUT_SECS),
            ) as resp:
                if resp.status >= 400:
                    logger.warning(f"Portal ingest {path} → HTTP {resp.status}")
                    return None
                return await resp.json()
    except Exception as exc:  # never propagate into the call path
        logger.warning(f"Portal ingest {path} failed (portal down?): {exc}")
        return None


async def report_call_start(
    *,
    call_sid: str,
    stream_sid: Optional[str] = None,
    exotel_account_sid: Optional[str] = None,
    caller_number: Optional[str] = None,
    language: Optional[str] = None,
    consent_captured: bool = False,
) -> None:
    """Register a new call. Idempotent on ``call_sid`` server-side.

    ``caller_number`` is raw here (localhost hop, shared-secret auth) and is
    masked + hashed by the portal before storage — it is never persisted raw.
    """
    await _post(
        "/api/voice/calls/start",
        {
            "call_sid": call_sid,
            "stream_sid": stream_sid,
            "exotel_account_sid": exotel_account_sid,
            "caller_number": caller_number,
            "language": language,
            "consent_captured": consent_captured,
        },
    )


async def report_turn(
    *,
    call_sid: str,
    role: str,
    text: str,
    language: Optional[str] = None,
    grounding_source: Optional[str] = None,
    llm_ttft_ms: Optional[int] = None,
    tts_ttfb_ms: Optional[int] = None,
) -> None:
    """Append one transcript turn (``role`` in caller|agent|grounding|system)."""
    if not text or not text.strip():
        return
    await _post(
        f"/api/voice/calls/{call_sid}/turn",
        {
            "role": role,
            "text": text,
            "language": language,
            "grounding_source": grounding_source,
            "llm_ttft_ms": llm_ttft_ms,
            "tts_ttfb_ms": tts_ttfb_ms,
        },
    )


async def report_call_end(
    *,
    call_sid: str,
    status: str = "completed",
    duration_seconds: Optional[int] = None,
    outcome: Optional[str] = None,
    escalated: bool = False,
    escalation_reason: Optional[str] = None,
) -> None:
    """Close the call and trigger the portal's post-call analytics seed."""
    await _post(
        f"/api/voice/calls/{call_sid}/end",
        {
            "status": status,
            "duration_seconds": duration_seconds,
            "outcome": outcome,
            "escalated": escalated,
            "escalation_reason": escalation_reason,
        },
    )


async def report_health(payload: dict[str, Any]) -> None:
    """Send one agent-health snapshot to the portal's heartbeat endpoint."""
    await _post("/api/voice/health/heartbeat", payload)
