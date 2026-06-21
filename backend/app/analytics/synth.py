"""Answer synthesiser — composes a grounded reply from query rows ONLY.

The synthesiser never sees the database; it only receives the output-filtered
rows. It must use only those rows (no invented numbers) and answer in the
caller's language. Live path uses the LLM; offline path templates the rows.
When there are no rows it returns an honest "no data" message — never a guess.
"""

from __future__ import annotations

from typing import Any

from app.analytics.model_config import build_chat_model
from app.analytics.planner import has_llm

_SYSTEM = """\
You are a careful hospital analytics assistant for Regency Healthcare. Answer \
the question using ONLY the DATA rows provided (JSON). Rules:
- Never invent or estimate numbers that are not in DATA.
- Be concise and executive-friendly; state the figures plainly.
- If DATA is empty, say the data is not available.
- Respond in {language_name}.
"""


def no_data_message(language: str) -> str:
    """Honest, bilingual 'no data' reply (no fabricated answer)."""
    if language == "hi":
        return "क्षमा करें, इस प्रश्न का उत्तर देने के लिए मेरे पास डेटा नहीं है।"
    return "I don't have the data to answer that question."


def _demo_synth(
    question: str, rows: list[dict[str, Any]], columns: list[str], language: str
) -> str:
    """Deterministic offline synthesiser — templates rows into a short summary."""
    if len(rows) == 1 and len(columns) == 1:
        col = columns[0]
        return f"{col.replace('_', ' ').title()}: {rows[0][col]}."
    lines = []
    for row in rows[:10]:
        lines.append(" · ".join(f"{col}={row[col]}" for col in columns))
    header = "परिणाम:" if language == "hi" else "Results:"
    return header + "\n" + "\n".join(lines)


async def _llm_synth(
    question: str, rows: list[dict[str, Any]], language: str
) -> str:
    """Compose the answer via the chat model, grounded strictly in rows."""
    import json

    language_name = "Hindi" if language == "hi" else "English"
    system = _SYSTEM.format(language_name=language_name)
    user = f"QUESTION: {question}\n\nDATA (JSON rows):\n{json.dumps(rows, ensure_ascii=False)}"
    model = build_chat_model()
    reply = await model.ainvoke([("system", system), ("human", user)])
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    return content.strip()


async def synthesize(
    question: str,
    rows: list[dict[str, Any]],
    columns: list[str],
    language: str = "en",
) -> str:
    """Return a grounded natural-language answer for the rows (or no-data)."""
    if not rows:
        return no_data_message(language)
    if has_llm():
        try:
            return await _llm_synth(question, rows, language)
        except Exception:  # noqa: BLE001 — LLM failure → deterministic template
            return _demo_synth(question, rows, columns, language)
    return _demo_synth(question, rows, columns, language)
