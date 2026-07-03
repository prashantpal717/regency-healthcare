"""Pure-function LangGraph nodes for the health-insights pipeline.

Each node accepts the running ``HealthInsightsState`` and returns a
partial dict that LangGraph merges in. No DB access — data is
pre-gathered before ``graph.invoke()``. No retries inside nodes — the
service layer wraps the whole graph in a single try/except so failures
fall back to a deterministic offline score.

Token discipline (per regeneration):
  • score_node     ≈ 280 in + 120 out  ≈ 400 tokens
  • summarise_node ≈ 340 in + 150 out  ≈ 490 tokens
  Total                                 ~ 900 tokens
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from app.ai.health_insights import prompts
from app.ai.health_insights.state import HealthInsightsState
from app.ai.openai_params import chat_output_kwargs
from app.config import settings


@lru_cache(maxsize=1)
def _openai_client():
    """Cached OpenAI client — None when no API key is configured."""
    if not settings.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI
        return OpenAI(api_key=settings.OPENAI_API_KEY)
    except Exception:
        return None


# ── Helpers ──────────────────────────────────────────────────────────


def _snapshot_payload(state: HealthInsightsState) -> str:
    """Serialise the patient snapshot into a compact JSON block.

    Kept compact (no pretty-printing) so the LLM's token budget is spent
    on values, not whitespace. Drops empty arrays so the model doesn't
    waste tokens reasoning about absent data.
    """
    payload = {
        "patient":          state.get("patient"),
        "latest_vitals":    state.get("latest_vitals"),
        "vitals_trend":     state.get("vitals_trend") or None,
        "medications":      state.get("medications") or None,
        "lab_findings":     state.get("lab_findings") or None,
        "recent_diagnoses": state.get("recent_diagnoses") or None,
    }
    clean = {k: v for k, v in payload.items() if v not in (None, [], {})}
    return json.dumps(clean, ensure_ascii=False, separators=(",", ":"))


def _fallback_score(state: HealthInsightsState) -> dict[str, Any]:
    """Deterministic rule-based scorer used when OpenAI is unreachable.

    Starts at 90 and deducts for: each chronic condition, each flagged
    lab value, BP > 130/85, FBS > 140. Crude but safe — guarantees the
    UI never sees a null score even in offline mode.
    """
    base = 90
    profile = state.get("patient") or {}
    base -= 4 * len(profile.get("conditions") or [])
    findings = state.get("lab_findings") or []
    base -= 3 * len([f for f in findings if f.get("flag") in ("high", "low")])
    base -= 8 * len([f for f in findings if f.get("flag") == "critical"])

    v = state.get("latest_vitals") or {}
    if v.get("bp"):
        try:
            sys_bp, dia_bp = (int(x) for x in v["bp"].split("/"))
            if sys_bp > 130 or dia_bp > 85: base -= 4
        except Exception:
            pass
    if v.get("blood_sugar") and v["blood_sugar"] > 140:
        base -= 4

    score = max(35, min(100, base))
    previous = profile.get("previous_score") or score
    delta = score - previous
    return {
        "score": score,
        "delta": delta,
        "factors": [
            {"label": "Chronic conditions",  "impact": "-" if profile.get("conditions") else "+",
             "note": f"{len(profile.get('conditions') or [])} on file"},
            {"label": "Flagged lab values",  "impact": "-" if findings else "+",
             "note": f"{len(findings)} in last 90 days"},
            {"label": "Latest vital signs",  "impact": "~",
             "note": "BP/sugar within manageable range" if score >= 70 else "needs review"},
        ],
    }


# ── Nodes ────────────────────────────────────────────────────────────


def score_node(state: HealthInsightsState) -> dict:
    """Generate the structured {score, delta, factors} payload.

    Uses OpenAI's JSON-mode for strict parseable output. Any parse
    failure falls through to the deterministic rule-based scorer so the
    response shape is never invalid.
    """
    client = _openai_client()
    if client is None:
        return _fallback_score(state)

    snapshot = _snapshot_payload(state)
    user_msg = (
        f"PATIENT SNAPSHOT (compact JSON):\n{snapshot}\n\n"
        f"previous_score: {state.get('previous_score') or 'none'}"
    )

    try:
        resp = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompts.SCORE_SYSTEM},
                {"role": "user",   "content": user_msg},
            ],
            response_format={"type": "json_object"},
            # Reasoning models spend budget on reasoning before the JSON, so the
            # cap is generous enough that the {score,delta,factors} object isn't
            # truncated; classic models keep the original 300.
            **chat_output_kwargs(reasoning_cap=700, classic_cap=300, classic_temp=0.2),
        )
        raw = resp.choices[0].message.content or "{}"
        parsed = json.loads(raw)
        score = int(parsed.get("score", 0))
        score = max(0, min(100, score))
        delta = int(parsed.get("delta", 0))
        # Clamp delta so a hallucinated huge swing doesn't reach the UI.
        delta = max(-20, min(20, delta))
        factors = parsed.get("factors") or []
        # Sanitise factor shape; drop unknown impact values.
        clean_factors = []
        for f in factors[:5]:
            impact = f.get("impact")
            if impact not in ("+", "-", "~"):
                impact = "~"
            clean_factors.append({
                "label":  str(f.get("label",  ""))[:60],
                "impact": impact,
                "note":   str(f.get("note",   ""))[:160],
            })
        return {"score": score, "delta": delta, "factors": clean_factors}
    except Exception:
        return _fallback_score(state)


def summarise_node(state: HealthInsightsState) -> dict:
    """Write the 80-110 word personalised summary for the patient.

    Falls back to a deterministic template when OpenAI is unreachable so
    the dashboard always renders something coherent and data-grounded.
    """
    client = _openai_client()
    lang = state.get("language", "en")
    score = state.get("score", 0)
    delta = state.get("delta", 0)
    delta_phrase = (
        f"up {delta} points since last reading"  if delta > 0 else
        f"down {abs(delta)} points since last reading" if delta < 0 else
        "unchanged from last reading"
    )

    if client is None:
        return {"summary": _fallback_summary(state, score, delta_phrase, lang)}

    snapshot = _snapshot_payload(state)
    user_msg = f"PATIENT SNAPSHOT:\n{snapshot}\n\nCurrent score: {score}\nChange: {delta_phrase}"

    try:
        resp = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompts.SUMMARY_SYSTEM.format(
                    language_name=prompts.language_name(lang),
                    score=score,
                    delta_phrase=delta_phrase,
                )},
                {"role": "user", "content": user_msg},
            ],
            **chat_output_kwargs(reasoning_cap=600, classic_cap=220, classic_temp=0.4),
        )
        text = (resp.choices[0].message.content or "").strip()
        return {"summary": text or _fallback_summary(state, score, delta_phrase, lang)}
    except Exception:
        return {"summary": _fallback_summary(state, score, delta_phrase, lang)}


def _fallback_summary(state: HealthInsightsState, score: int, delta_phrase: str, lang: str) -> str:
    """Deterministic summary used when OpenAI is unavailable.

    Composes a short data-grounded narrative directly from the snapshot
    so the user still sees their actual numbers reflected. Never
    invents facts.
    """
    profile = state.get("patient") or {}
    name = profile.get("name", "there")
    conditions = profile.get("conditions") or []
    meds = state.get("medications") or []
    v = state.get("latest_vitals") or {}
    findings = state.get("lab_findings") or []

    bp = v.get("bp")
    sugar = v.get("blood_sugar")

    if lang == "hi":
        parts = [
            f"नमस्ते {name}, आपका वर्तमान स्वास्थ्य स्कोर {score} है ({delta_phrase})।",
        ]
        if conditions:
            parts.append(f"दर्ज स्थितियाँ: {', '.join(conditions)}।")
        if bp or sugar:
            v_bits = []
            if bp:    v_bits.append(f"BP {bp}")
            if sugar: v_bits.append(f"शुगर {sugar} mg/dL")
            parts.append("नवीनतम मान — " + ", ".join(v_bits) + "।")
        if meds:
            parts.append(f"{len(meds)} सक्रिय दवाएँ चल रही हैं।")
        if findings:
            parts.append(f"पिछले 90 दिनों में {len(findings)} फ्लैग किए गए लैब परिणाम।")
        parts.append("किसी भी प्रश्न के लिए 92 2805 2805 पर कॉल करें।")
        return " ".join(parts)

    parts = [f"Hi {name}, your current health score is {score} ({delta_phrase})."]
    if conditions:
        parts.append(f"On file: {', '.join(conditions)}.")
    if bp or sugar:
        v_bits = []
        if bp:    v_bits.append(f"BP {bp}")
        if sugar: v_bits.append(f"fasting sugar {sugar} mg/dL")
        parts.append("Latest vitals: " + ", ".join(v_bits) + ".")
    if meds:
        parts.append(f"You're on {len(meds)} active medication(s); keep them on schedule.")
    if findings:
        parts.append(f"{len(findings)} lab value(s) flagged in the last 90 days — discuss at your next visit.")
    parts.append("Call 92 2805 2805 if you need anything.")
    return " ".join(parts)
