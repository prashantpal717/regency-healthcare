"""
WebSocket entrypoint for Exotel's Voicebot applet (Aria-Voice sidecar).

Point your Exotel App Bazaar Voicebot applet at:
    wss://YOUR_TUNNEL_DOMAIN/ws/exotel

Exotel sends a handful of JSON events over the socket before audio starts
flowing. We read the first events to pull out stream_sid/call_sid (and the
caller's number when present), then hand off to the Pipecat pipeline in bot.py.

Field names confirmed against pipecat-ai's parse_telephony_websocket (Exotel's
"start" event nests snake_case stream_sid/call_sid/account_sid under "start" —
unlike Twilio's camelCase).

Run locally (port 8001 — the healthcare portal owns 8000/3000):
    uvicorn server:app --host 0.0.0.0 --port 8001

Expose it to Exotel with a FREE local tunnel (no paid infra):
    cloudflared tunnel --url http://localhost:8001      # stable-ish, recommended
    # or:  ngrok http 8001                              # free tier: URL changes per restart
Then set the wss:// tunnel URL in the Exotel App Bazaar config.

A process-level health heartbeat is posted to the portal so the Command Centre
shows the agent as up even between calls. It carries the rolling STT/LLM/TTS
first-byte medians and error rate collected by ``voice_metrics``.
"""

import asyncio
import json
import os
import time

import aiohttp
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from loguru import logger

import portal_client
import voice_metrics
from bot import run_bot

app = FastAPI(title="Saral Aria-Voice")

# Process-level telemetry for the heartbeat.
_STARTED_AT = time.monotonic()
_active_calls = 0
_HEARTBEAT_INTERVAL_SECS = 30

#: The reachability probe leaves the machine and comes back through the ngrok
#: edge, so it is metered against the tunnel's request quota. Every heartbeat
#: would be ~2.9k requests/day for a signal that changes on the timescale of a
#: tunnel restart; every 5th (~2.5 min) is plenty, and the cached verdict is
#: reported in between so the dashboard field never flickers to null.
_REACHABILITY_EVERY_N_BEATS = 5
_reachability_cache: bool | None = None
_beat_count = 0


def _rss_mb() -> float | None:
    """Resident set size in MB via stdlib ``resource`` (no psutil dependency).

    ``ru_maxrss`` is kilobytes on Linux and bytes on macOS — normalise both.
    """
    try:
        import resource
        import sys as _sys

        maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(maxrss / (1024 if _sys.platform == "darwin" else 1) / 1024, 1)
    except Exception:
        return None


async def _probe_sarvam_status() -> str:
    """Cheap credits/auth probe against Sarvam's REST tier.

    Returns "ok" on 2xx, "degraded" on 401/402/403 (credits exhausted or key
    rotated — the well-documented "voicebot silent, containers healthy"
    failure mode; see the sarvam-credits-outage memory), "unknown" otherwise
    (network hiccup — no signal, not a diagnosis). Best-effort: caller
    swallows exceptions. A HEAD to the STT endpoint costs nothing and gates
    exactly what a real call would try to do next.
    """
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        return "unknown"
    try:
        async with aiohttp.ClientSession() as s:
            async with s.head(
                "https://api.sarvam.ai/speech-to-text",
                headers={"api-subscription-key": api_key},
                timeout=aiohttp.ClientTimeout(total=3.0),
            ) as r:
                if r.status in (401, 402, 403):
                    return "degraded"
                return "ok"
    except Exception:
        return "unknown"


def _public_base_url() -> str | None:
    """The https base URL Exotel reaches this sidecar on, or None if unknown.

    ``PUBLIC_TUNNEL_URL`` wins when set; otherwise the reserved ngrok domain
    from ``NGROK_VOICE_DOMAIN`` (what ``make voice-tunnel`` opens) is enough to
    reconstruct it. Exotel is configured with a ``wss://`` URL, so accept that
    spelling and normalise it — the probe below needs http(s).
    """
    raw = (os.getenv("PUBLIC_TUNNEL_URL") or "").strip()
    if not raw:
        domain = (os.getenv("NGROK_VOICE_DOMAIN") or "").strip()
        if not domain:
            return None
        raw = domain if "://" in domain else f"https://{domain}"
    if raw.startswith("wss://"):
        raw = "https://" + raw[len("wss://"):]
    elif raw.startswith("ws://"):
        raw = "http://" + raw[len("ws://"):]
    return raw.rstrip("/")


async def _probe_public_reachability(base_url: str | None) -> bool | None:
    """Can Exotel actually reach this sidecar? None when we can't tell.

    Previously this was hardcoded ``True`` — a permanently green light on a
    health dashboard, which is worse than no light at all. Exotel reaches the
    bot over the public tunnel, so fetching our own ``/health`` through that
    public URL exercises the exact inbound path a real call takes: DNS → ngrok
    edge → local uvicorn. A failure here means every inbound call fails, which
    is precisely what the card should be shouting about.

    Returns None (rendered as an em dash, not a false red) when no public URL
    is configured — that is an unknown, not an outage.
    """
    if not base_url:
        return None
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"{base_url}/health", timeout=aiohttp.ClientTimeout(total=3.0)
            ) as r:
                return 200 <= r.status < 300
    except Exception as exc:
        logger.warning(f"public reachability probe failed for {base_url}: {exc}")
        return False


async def _heartbeat_loop() -> None:
    """Post an agent-health snapshot to the portal every interval, forever."""
    while True:
        # Probe Sarvam BEFORE reporting so the dashboard sees credits/auth
        # outages the moment they start (previously hardcoded "ok" hid the
        # 402/credits outage that manifests as silent-mid-call drops).
        sarvam_status = await _probe_sarvam_status()
        if sarvam_status == "degraded":
            logger.error(
                "Sarvam API returned 401/402/403 — credits likely exhausted or "
                "SARVAM_API_KEY rotated. Live calls will disconnect silently "
                "until this is resolved."
            )
        base_url = _public_base_url()
        global _reachability_cache, _beat_count
        if _beat_count % _REACHABILITY_EVERY_N_BEATS == 0:
            _reachability_cache = await _probe_public_reachability(base_url)
        _beat_count += 1
        reachable = _reachability_cache
        if reachable is False:
            logger.error(
                f"Public tunnel {base_url} is not answering — Exotel cannot "
                "reach this sidecar and every inbound call will fail. Is "
                "`make voice-tunnel` running?"
            )
        try:
            await portal_client.report_health(
                {
                    "source": "voicebot",
                    "sarvam_status": sarvam_status,
                    "exotel_webhook_ok": reachable,
                    "active_calls": _active_calls,
                    "uptime_seconds": int(time.monotonic() - _STARTED_AT),
                    "rss_mb": _rss_mb(),
                    # None, never "", so the portal stores NULL and the
                    # dashboard hides the card instead of rendering a blank.
                    "tunnel_url": base_url,
                    # Rolling STT/LLM/TTS first-byte medians + error rate from
                    # the live pipeline. Omitted from this payload until
                    # 2026-08-31, which is why the portal's latency columns
                    # were NULL in all 5.6k stored snapshots. Keys are None
                    # between calls (no recent samples) — the dashboard renders
                    # an em dash rather than a stale number.
                    **voice_metrics.snapshot(),
                }
            )
        except Exception as exc:  # heartbeat must never crash the server
            logger.warning(f"heartbeat failed (non-fatal): {exc}")
        await asyncio.sleep(_HEARTBEAT_INTERVAL_SECS)


@app.on_event("startup")
async def _start_heartbeat() -> None:
    asyncio.create_task(_heartbeat_loop())


@app.get("/health")
async def health():
    return {"status": "ok", "active_calls": _active_calls}


def _extract_caller_number(start_data: dict) -> str | None:
    """Best-effort caller number from Exotel's "start" payload.

    Exotel places the caller under ``from`` and/or inside
    ``custom_parameters``; field availability varies by applet config, so we
    try the common spots and return None if absent. The portal masks + hashes
    it — it is never persisted raw.
    """
    if not isinstance(start_data, dict):
        return None
    if start_data.get("from"):
        return str(start_data["from"])
    params = start_data.get("custom_parameters") or {}
    if isinstance(params, dict):
        for key in ("From", "from", "caller_id", "CallFrom"):
            if params.get(key):
                return str(params[key])
    return None


@app.websocket("/ws/exotel")
async def exotel_ws(websocket: WebSocket):
    global _active_calls
    await websocket.accept()

    stream_sid = None
    call_sid = None
    caller_number = None

    try:
        # Exotel sends a "connected" event first, then a "start" event carrying
        # stream_sid/call_sid. Read until we have the stream id.
        while stream_sid is None:
            raw = await websocket.receive_text()
            event = json.loads(raw)
            logger.debug(f"Exotel event before stream start: {event}")

            if event.get("event") == "start":
                start_data = event.get("start", {})
                stream_sid = start_data.get("stream_sid")
                call_sid = start_data.get("call_sid")
                caller_number = _extract_caller_number(start_data)

        logger.info(f"Call started: call_sid={call_sid} stream_sid={stream_sid}")
        _active_calls += 1
        try:
            await run_bot(
                websocket,
                stream_sid=stream_sid,
                call_sid=call_sid,
                caller_number=caller_number,
            )
        finally:
            _active_calls = max(0, _active_calls - 1)

    except WebSocketDisconnect:
        logger.info("Exotel disconnected the call")
    except Exception:
        logger.exception("Unhandled error in Exotel WebSocket handler")
