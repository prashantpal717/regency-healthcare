"""Lab interpretation pipeline — rule-based floor + best-effort LLM (L2-C).

Design §4: the model is **never on the critical path**. The pipeline always
returns a valid bilingual summary from the deterministic rule engine
(:mod:`app.services.lab_summary`); a bounded, best-effort LLM node only
*enriches* the English narrative with clinical correlation. Any failure —
no key, timeout, parse error, or missing ``langgraph`` dependency — yields
the rule-based summary with ``ai_enriched=False``. Output is a *draft*; a
pathologist edits/accepts it at sign-out (HITL — root rule #2), so nothing
AI-written reaches a patient unreviewed.

Pipeline nodes (mirrors a LangGraph: gather → rule_flag → llm_narrate →
assemble). When ``langgraph`` is importable the nodes run as a compiled
``StateGraph``; otherwise the same nodes run sequentially. Either way the
behaviour is identical.
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from app.ai import get_llm_client
from app.config import settings
from app.models.lab_report import LabResultStatus
from app.services import lab_summary

log = structlog.get_logger()

# Hard ceiling so a slow model never delays a caller. The rule-based summary
# is returned the instant this elapses.
_LLM_TIMEOUT_SECONDS = 12.0


def _ai_enabled() -> bool:
    """True only when a real provider key is configured (else rule-based only)."""
    return bool(settings.ANTHROPIC_API_KEY) or bool(settings.OPENAI_API_KEY)


# ── Nodes ───────────────────────────────────────────────────────────────────


def node_rule_flag(state: dict[str, Any]) -> dict[str, Any]:
    """Deterministic floor — always produces a valid bilingual summary."""
    en, hi = lab_summary.build_summary(
        state["panel_name_en"], state.get("panel_name_hi"), state["items"]
    )
    state["summary_en"] = en
    state["summary_hi"] = hi
    state["ai_enriched"] = False
    return state


async def node_llm_narrate(state: dict[str, Any]) -> dict[str, Any]:
    """Best-effort enrichment. Bounded + swallows every error."""
    if not _ai_enabled():
        return state

    abnormal = [i for i in state["items"] if i["status"] != LabResultStatus.normal]
    # Nothing clinically notable → the rule-based line is already sufficient.
    if not abnormal:
        return state

    findings = "; ".join(
        f"{i['name_en']} {i['value']} {i['unit']} ({i['status'].value})"
        for i in abnormal
    )
    system = (
        "You are a clinical pathologist writing a concise, factual "
        "interpretation of abnormal lab results for the ordering doctor. "
        "2-3 sentences. State likely clinical significance and a sensible "
        "next step. Do not invent values. Do not give a diagnosis as "
        "certain. Plain English."
    )
    user = (
        f"Panel: {state['panel_name_en']}. Abnormal findings: {findings}. "
        f"Rule-based note: {state['summary_en']}"
    )
    try:
        client = get_llm_client()
        text = await asyncio.wait_for(
            client.complete(system, [{"role": "user", "content": user}]),
            timeout=_LLM_TIMEOUT_SECONDS,
        )
        text = (text or "").strip()
        if text:
            # Keep the deterministic findings line, append the AI narrative.
            state["summary_en"] = f"{state['summary_en']}\n\nInterpretation: {text}"
            state["ai_enriched"] = True
    except Exception as exc:  # timeout, API error, stub — never propagate
        log.info("lab_interpretation_llm_skipped", error=str(exc))
    return state


def node_assemble(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary_en": state["summary_en"],
        "summary_hi": state["summary_hi"],
        "ai_enriched": state["ai_enriched"],
    }


# ── Orchestration ───────────────────────────────────────────────────────────


async def _run_sequential(state: dict[str, Any]) -> dict[str, Any]:
    state = node_rule_flag(state)
    state = await node_llm_narrate(state)
    return node_assemble(state)


async def generate(
    panel_name_en: str,
    panel_name_hi: str | None,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return ``{summary_en, summary_hi, ai_enriched}`` for a result set.

    ``items`` entries need: ``name_en``, ``name_hi``, ``value``, ``unit``,
    ``status`` (:class:`LabResultStatus`), ``ref_low``, ``ref_high``.
    """
    state: dict[str, Any] = {
        "panel_name_en": panel_name_en,
        "panel_name_hi": panel_name_hi,
        "items": items,
    }
    try:
        # Use LangGraph when available; fall back to the same nodes sequentially.
        from langgraph.graph import END, START, StateGraph  # type: ignore

        graph = StateGraph(dict)
        graph.add_node("rule_flag", node_rule_flag)
        graph.add_node("llm_narrate", node_llm_narrate)
        graph.add_node("assemble", node_assemble)
        graph.add_edge(START, "rule_flag")
        graph.add_edge("rule_flag", "llm_narrate")
        graph.add_edge("llm_narrate", "assemble")
        graph.add_edge("assemble", END)
        compiled = graph.compile()
        result = await compiled.ainvoke(state)
        return {
            "summary_en": result["summary_en"],
            "summary_hi": result["summary_hi"],
            "ai_enriched": result.get("ai_enriched", False),
        }
    except Exception as exc:
        # ImportError (no langgraph) or any graph error → sequential path.
        log.debug("lab_interpretation_sequential", reason=str(exc))
        return await _run_sequential(state)
