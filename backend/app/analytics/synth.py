"""Answer synthesiser — composes a grounded reply from query rows ONLY.

The synthesiser never sees the database; it receives per-domain, output-filtered
outputs. It must use only those rows (no invented numbers) and answer in the
caller's language. Live path uses the LLM; offline path templates the rows.
Handles both single-domain answers and cross-domain summaries; empty results
return an honest bilingual "no data" message.
"""

from __future__ import annotations

import json
from typing import Any

from app.analytics.model_config import build_chat_model
from app.analytics.planner import has_llm

_SYSTEM = """\
You are a careful hospital analytics assistant for Regency Healthcare. Answer \
the question using ONLY the DATA provided (JSON, grouped by domain). Rules:
- Never invent or estimate numbers that are not in DATA.
- Be concise and executive-friendly; state the figures plainly.
- For multiple domains, give a short cross-domain summary.
- If DATA is empty, say the data is not available.
- Respond in {language_name}.
"""


def no_data_message(language: str) -> str:
    """Honest, bilingual 'no data' reply (no fabricated answer)."""
    if language == "hi":
        return "क्षमा करें, इस प्रश्न का उत्तर देने के लिए मेरे पास डेटा नहीं है।"
    return "I don't have the data to answer that question."


def _summary_line(output: dict[str, Any], language: str) -> str:
    """Short value summary for one domain output (scalar or small table)."""
    hi = language == "hi"
    rows: list[dict[str, Any]] = output.get("rows", [])
    columns: list[str] = output.get("columns", [])
    metric_label = output.get("metric_label_hi") if hi else output.get("metric_label_en")

    if len(rows) == 1 and len(columns) == 1:
        value = rows[0][columns[0]]
        return f"{metric_label or columns[0]}: {value}"

    parts = [", ".join(f"{col}={row[col]}" for col in columns) for row in rows[:5]]
    body = "; ".join(parts)
    return f"{metric_label}: {body}" if metric_label else body


def _demo_synth(domain_outputs: list[dict[str, Any]], language: str) -> str:
    """Deterministic offline synthesiser (single- or cross-domain)."""
    hi = language == "hi"
    if len(domain_outputs) == 1:
        return _summary_line(domain_outputs[0], language)

    header = "क्षेत्र-वार सारांश:" if hi else "Cross-domain summary:"
    lines = []
    for output in domain_outputs:
        label = output["label_hi"] if hi else output["label_en"]
        lines.append(f"• {label} — {_summary_line(output, language)}")
    return header + "\n" + "\n".join(lines)


async def _llm_synth(question: str, domain_outputs: list[dict[str, Any]], language: str) -> str:
    """Compose the answer via the chat model, grounded strictly in the outputs."""
    language_name = "Hindi" if language == "hi" else "English"
    payload = [
        {"domain": o["label_en"], "metric": o.get("metric_label_en"), "rows": o["rows"]}
        for o in domain_outputs
    ]
    system = _SYSTEM.format(language_name=language_name)
    data_json = json.dumps(payload, ensure_ascii=False)
    user = f"QUESTION: {question}\n\nDATA (JSON by domain):\n{data_json}"
    model = build_chat_model()
    reply = await model.ainvoke([("system", system), ("human", user)])
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    return content.strip()


async def synthesize(
    question: str,
    domain_outputs: list[dict[str, Any]],
    language: str = "en",
) -> str:
    """Return a grounded answer for the per-domain outputs (or honest no-data)."""
    if not domain_outputs:
        return no_data_message(language)
    if has_llm():
        try:
            return await _llm_synth(question, domain_outputs, language)
        except Exception:  # noqa: BLE001 — LLM failure → deterministic template
            return _demo_synth(domain_outputs, language)
    return _demo_synth(domain_outputs, language)
