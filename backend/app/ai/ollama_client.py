"""Optional on-device LLM client (Ollama) for offline post-call analysis.

Why Ollama here (and not the existing OpenAI Aria path)?
    The voice path is DPDP data-localisation constrained — caller transcripts
    must not leave the machine. Ollama runs **locally** (default
    ``localhost:11434``), so it is sovereignty-safe, unlike the OpenAI-backed
    Aria-Chat / analytics pipelines. It is used ONLY for the post-call
    intelligence pipeline (intent / sentiment / entities), never on the
    latency-critical live call path.

Offline-first contract:
    :func:`chat_json` returns ``None`` on ANY failure (Ollama not installed,
    not running, model not pulled, timeout, malformed output). The caller
    (:mod:`app.services.voice_analytics_service`) then falls back to the
    deterministic rule-based analyser, so the pipeline always completes.
"""

from __future__ import annotations

import json
from typing import Any, Optional

import httpx
import structlog

log = structlog.get_logger()


async def chat_json(
    system: str,
    user: str,
    *,
    model: str,
    base_url: str = "http://localhost:11434",
    timeout: float = 20.0,
) -> Optional[dict[str, Any]]:
    """Ask a local Ollama model for a single JSON object. Never raises.

    Uses Ollama's ``/api/chat`` with ``format="json"`` and ``stream=False`` so
    the whole structured reply arrives in one response. Returns the parsed dict,
    or ``None`` if Ollama is unreachable / the model is missing / the output
    isn't valid JSON — every failure path is swallowed and logged at WARNING.

    Args:
        system: System instruction (defines the JSON contract).
        user:   The content to analyse (the transcript).
        model:  Ollama model tag, e.g. ``"qwen2.5:3b"`` / ``"llama3.2:3b"``.
        base_url: Ollama server base URL (local).
        timeout: Hard cap; analytics is background work, not latency-critical.
    """
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{base_url.rstrip('/')}/api/chat", json=payload)
            if resp.status_code != 200:
                log.warning("ollama_non_200", status=resp.status_code, model=model)
                return None
            data = resp.json()
            content = (data.get("message") or {}).get("content") or ""
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
    except Exception as exc:  # unreachable / timeout / bad JSON → fall back
        log.warning("ollama_unavailable", error=str(exc), model=model)
        return None
