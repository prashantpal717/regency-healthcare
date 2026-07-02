"""Answer synthesiser — composes a grounded reply from query rows ONLY.

The synthesiser never sees the database; it receives per-domain, output-filtered
outputs. It must use only those rows (no invented numbers) and answer in the
caller's language. Live path uses the LLM; offline path templates the rows.

Deep-insight layer (M7): answers are multi-layered — the figures, then
"Insights" derived *deterministically from the returned rows* (highest/lowest,
spread, capacity flags), then a recommendation phrased only from those observed
facts. Empty results return an honest bilingual "no data" message that states
what IS available (the certified capabilities of the consulted domains) —
confidently stating what is missing instead of a dead-end apology.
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
- Structure the answer as: (1) a one-line headline with the direct figure(s); \
(2) the supporting figures per domain/metric; (3) "Insight:" one or two \
observations computable from DATA alone (comparisons, gaps, outliers); \
(4) "Recommended action:" one practical step phrased strictly from those \
observations — never from outside knowledge of specific numbers.
- Be concise and executive-friendly.
- If DATA is empty, say the data is not available.
- Respond in {language_name}.
"""

# Metrics whose values are utilisation percentages — drives the capacity flag.
_CAPACITY_HINTS = ("occupancy", "load")
_CAPACITY_THRESHOLD = 85


def no_data_message(language: str, suggestions: list[str] | None = None) -> str:
    """Honest, bilingual 'no data' reply that states what IS answerable."""
    if language == "hi":
        msg = (
            "क्षमा करें, इस प्रश्न का उत्तर देने के लिए मेरे पास डेटा नहीं है — "
            "कोई प्रमाणित मीट्रिक या सुरक्षित क्वेरी आपके प्रश्न से मेल नहीं खाई।"
        )
        if suggestions:
            msg += "\nमैं ये प्रमाणित मीट्रिक उत्तर दे सकती हूँ: " + " · ".join(suggestions)
        return msg
    msg = (
        "I don't have the data to answer that question — no certified metric "
        "or safe query matched it."
    )
    if suggestions:
        msg += "\nI can answer these certified metrics: " + " · ".join(suggestions)
    return msg


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _numeric_columns(rows: list[dict[str, Any]], columns: list[str]) -> list[str]:
    return [c for c in columns if rows and all(_is_number(r.get(c)) for r in rows)]


def _summary_line(output: dict[str, Any], language: str) -> str:
    """Short value summary for one metric output (scalar or small table)."""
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


def _insights(domain_outputs: list[dict[str, Any]], language: str) -> list[str]:
    """Deterministic observations computed from the returned rows ONLY.

    Highest/lowest + spread for any multi-row numeric result, plus a capacity
    flag when a utilisation metric crosses the threshold. Every number here is
    lifted from the rows — nothing is estimated.
    """
    hi = language == "hi"
    notes: list[str] = []
    flagged: list[tuple[str, Any, Any]] = []  # (entity, value, metric label)

    for output in domain_outputs:
        rows = output.get("rows", [])
        columns = output.get("columns", [])
        if len(rows) < 2:
            continue
        numeric = _numeric_columns(rows, columns)
        if not numeric:
            continue
        value_col = numeric[0]
        label_col = next((c for c in columns if c not in numeric), None)
        top = max(rows, key=lambda r: r[value_col])
        bottom = min(rows, key=lambda r: r[value_col])
        metric_label = (
            output.get("metric_label_hi") if hi else output.get("metric_label_en")
        ) or value_col
        top_name = str(top.get(label_col, "")) if label_col else ""
        bottom_name = str(bottom.get(label_col, "")) if label_col else ""
        if hi:
            notes.append(
                f"{metric_label}: उच्चतम {top_name} ({top[value_col]}), "
                f"न्यूनतम {bottom_name} ({bottom[value_col]})"
            )
        else:
            notes.append(
                f"{metric_label}: highest {top_name} ({top[value_col]}), "
                f"lowest {bottom_name} ({bottom[value_col]})"
            )

        metric_key = (output.get("metric_key") or "").lower()
        if any(h in metric_key for h in _CAPACITY_HINTS) and top[value_col] >= _CAPACITY_THRESHOLD:
            flagged.append((top_name, top[value_col], metric_label))

    for name, value, metric_label in flagged:
        if hi:
            notes.append(
                f"⚠ {name} में {metric_label} {value} पर है (≥{_CAPACITY_THRESHOLD}) — "
                "क्षमता की समीक्षा करें।"
            )
        else:
            notes.append(
                f"⚠ {metric_label} at {name} is {value} (≥{_CAPACITY_THRESHOLD}) — "
                "review capacity planning there."
            )
    return notes


def _demo_synth(domain_outputs: list[dict[str, Any]], language: str) -> str:
    """Deterministic offline synthesiser — figures, then grounded insights."""
    hi = language == "hi"

    if len(domain_outputs) == 1:
        lines = [_summary_line(domain_outputs[0], language)]
    else:
        # Only claim "cross-domain" when the outputs genuinely span domains; a
        # single-domain multi-metric answer gets a plain summary header.
        cross = len({o["domain"] for o in domain_outputs}) > 1
        if cross:
            header = "क्षेत्र-वार सारांश:" if hi else "Cross-domain summary:"
        else:
            header = "सारांश:" if hi else "Summary:"
        lines = [header]
        for output in domain_outputs:
            label = output["label_hi"] if hi else output["label_en"]
            lines.append(f"• {label} — {_summary_line(output, language)}")

    insights = _insights(domain_outputs, language)
    if insights:
        lines.append("अंतर्दृष्टि:" if hi else "Insights:")
        lines.extend(f"• {n}" for n in insights)
    return "\n".join(lines)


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
    *,
    suggestions: list[str] | None = None,
) -> str:
    """Return a grounded answer for the per-domain outputs (or honest no-data)."""
    if not domain_outputs:
        return no_data_message(language, suggestions)
    if has_llm():
        try:
            return await _llm_synth(question, domain_outputs, language)
        except Exception:  # noqa: BLE001 — LLM failure → deterministic template
            return _demo_synth(domain_outputs, language)
    return _demo_synth(domain_outputs, language)
