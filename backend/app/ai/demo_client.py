"""Deterministic LLM fallback — no API key required.

Used when ``ANTHROPIC_API_KEY`` is unset or ``AI_MODE=demo``.  Loads
canned responses from ``demo_responses.json`` on first instantiation,
matches the user's last message against keyword lists, and streams the
result character-by-character (30 ms delay) to simulate real latency.

Structured-output intents (``"differentials"``, ``"soap"``) return
hardcoded JSON stubs so callers that parse the response always get a
valid shape even in demo mode.

Language detection: if ``language="auto"`` is passed, the client checks
for Devanagari characters and picks Hindi or English accordingly.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
from collections.abc import AsyncIterator
from typing import Any

import structlog

from app.ai.client import LLMClient

log = structlog.get_logger()

_RESPONSES_PATH = pathlib.Path(__file__).parent / "demo_responses.json"

_HINDI_CHARS = set("अआइईउऊएऐओऔकखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह")


def _is_hindi(text: str) -> bool:
    return any(ch in _HINDI_CHARS for ch in text)


class DemoClient(LLMClient):
    """Deterministic fallback — no API key required.

    Reads demo_responses.json once at class level, matches by keyword, and
    streams character-by-character with 30 ms delay to simulate real streaming.
    """

    _data: dict[str, Any] | None = None

    def __init__(self) -> None:
        if DemoClient._data is None:
            DemoClient._data = json.loads(_RESPONSES_PATH.read_text(encoding="utf-8"))
            log.debug("demo_client_loaded", responses=len(DemoClient._data["responses"]))

    @property
    def _responses(self) -> list[dict[str, Any]]:
        assert DemoClient._data is not None
        return DemoClient._data["responses"]

    def _find_response(self, messages: list[dict], **kwargs: Any) -> str:
        # Extract last user message
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
        )
        text_lower = last_user.lower()
        lang = kwargs.get("language", "en")
        if lang == "auto":
            lang = "hi" if _is_hindi(last_user) else "en"

        # Emergency check first — always highest priority
        emergency_entry = next(
            (r for r in self._responses if r["id"] == "emergency"), None
        )
        if emergency_entry:
            kw_en = emergency_entry.get("keywords_en", [])
            kw_hi = emergency_entry.get("keywords_hi", [])
            if any(kw in text_lower for kw in kw_en + kw_hi):
                return emergency_entry.get(f"text_{lang}", emergency_entry["text_en"])

        # Keyword match against all responses
        for entry in self._responses:
            if entry["id"] == "emergency":
                continue
            kw_en = entry.get("keywords_en", [])
            kw_hi = entry.get("keywords_hi", [])
            if any(kw in text_lower for kw in kw_en + kw_hi):
                return entry.get(f"text_{lang}", entry["text_en"])

        # Fallback default
        assert DemoClient._data is not None
        return DemoClient._data.get(f"default_{lang}", DemoClient._data["default_en"])

    async def complete(self, system: str, messages: list[dict], **kwargs: Any) -> str:
        # For structured outputs (SOAP, differentials) return a sensible JSON stub
        intent = kwargs.get("intent", "chat")
        if intent == "differentials":
            return json.dumps(
                {
                    "differentials": [
                        {
                            "condition": "Viral Upper Respiratory Tract Infection",
                            "probability": 0.55,
                            "reasoning": "Most common cause given symptom pattern",
                            "investigations": ["CBC", "CRP", "Throat swab"],
                        },
                        {
                            "condition": "Bacterial Pharyngitis",
                            "probability": 0.30,
                            "reasoning": "Cannot exclude without culture",
                            "investigations": ["Throat culture", "Rapid strep test"],
                        },
                        {
                            "condition": "Influenza",
                            "probability": 0.15,
                            "reasoning": "Seasonal consideration",
                            "investigations": ["Rapid influenza antigen test"],
                        },
                    ]
                }
            )
        if intent == "soap":
            return json.dumps(
                {
                    "subjective": "Patient presents with chief complaint as noted. Symptoms duration and severity as described.",
                    "objective": "Vitals within normal limits. [needs clarification: physical examination findings]",
                    "assessment": "Provisional diagnosis pending further evaluation. [needs clarification: confirm with investigations]",
                    "plan": "1. Investigations as ordered. 2. Symptomatic management. 3. Follow-up in 1 week or earlier if symptoms worsen.",
                }
            )
        return self._find_response(messages, **kwargs)

    async def stream(
        self, system: str, messages: list[dict], **kwargs: Any
    ) -> AsyncIterator[str]:
        response = await self.complete(system, messages, **kwargs)
        for char in response:
            yield char
            await asyncio.sleep(0.03)  # 30 ms delay — simulates real streaming
