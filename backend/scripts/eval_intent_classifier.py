"""Evaluate Aria's intent classification across English, Hindi and Hinglish.

    cd backend && python -m scripts.eval_intent_classifier            # graph mode
    cd backend && python -m scripts.eval_intent_classifier --mode prompt
    cd backend && python -m scripts.eval_intent_classifier --mode both --json out.json

Why this exists
---------------
``_keyword_intent_fallback`` was English-only for its whole life, so Hindi and
Hinglish emergencies silently fell through to the RAG path. That was caught by
reading the code, not by any measurement — nothing in the repo could answer
"how well does intent classification actually work in Hindi?". This harness
answers it, and can gate a regression before it reaches patients.

The two modes, and why the distinction is the whole point
--------------------------------------------------------
``graph``
    Runs the real :func:`classify_intent_node`. This is what a patient
    experiences: deterministic guardrails, the emergency override, the LLM, and
    the keyword fallback, in production order. **This is the number that matters
    for safety.**

``prompt``
    Calls the LLM directly with ``prompts.INTENT_PROMPT``, bypassing every
    deterministic layer, and measures the prompt in isolation.

Running only ``graph`` would be self-deceiving: recognised emergencies
short-circuit before the model is ever consulted, so emergency accuracy would
read 100% while telling you nothing about whether the prompt understands Hindi.
Running only ``prompt`` would understate real-world safety, because it discards
the overrides that exist precisely to cover the model's misses. ``--mode both``
reports them side by side, and the gap between them *is* the value the
deterministic layer adds.

Cost and safety
---------------
* Every message in the dataset is synthetic. No patient data, and the numeric
  cases use documentation-style digits.
* ``graph`` mode spends nothing on cases the deterministic layers resolve.
* With no ``OPENAI_API_KEY`` configured the script still runs and says so:
  ``graph`` mode degrades to the deterministic path (a genuinely useful floor
  measurement), and ``prompt`` mode is skipped rather than failing.
* ``--limit`` samples the set; ``--dry-run`` prints the plan and cost estimate
  without calling anything.

Exit codes (so CI can gate on it)
---------------------------------
``0`` thresholds met · ``1`` a threshold was missed · ``2`` bad usage/dataset.

Emergency recall is the gating metric and defaults to 1.0. It is deliberately
not averaged into overall accuracy when deciding pass/fail: a missed emergency
and a misfiled billing question are not commensurable, and a single headline
accuracy number would let the former hide behind the latter.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage

from app.aria import prompts
from app.aria.nodes import classify_intent_node
from app.aria.state import INTENT_LABELS
from app.config import settings

_DATA = Path(__file__).parent / "eval_data" / "intent_cases.json"

# Rough per-call token cost of INTENT_PROMPT, used only for the estimate banner.
_TOKENS_PER_CALL = 80


@dataclass
class Case:
    id: str
    message: str
    lang: str
    expected: str
    tags: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class Result:
    case: Case
    predicted: str
    used_llm: bool

    @property
    def ok(self) -> bool:
        return self.predicted == self.case.expected


def load_cases(path: Path = _DATA) -> list[Case]:
    """Load and validate the eval set.

    Raises:
        ValueError: dataset is malformed or references an unknown intent label
            (which would otherwise show up as a silent 0% for that label).
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases: list[Case] = []
    seen: set[str] = set()
    for entry in raw["cases"]:
        case = Case(
            id=entry["id"],
            message=entry["message"],
            lang=entry["lang"],
            expected=entry["expected"],
            tags=list(entry.get("tags") or []),
            note=entry.get("note", ""),
        )
        if case.expected not in INTENT_LABELS:
            raise ValueError(f"{case.id}: unknown expected label {case.expected!r}")
        if case.id in seen:
            raise ValueError(f"duplicate case id {case.id!r}")
        seen.add(case.id)
        cases.append(case)
    if not cases:
        raise ValueError("eval set is empty")
    return cases


# ── Predictors ───────────────────────────────────────────────────────────────


def predict_graph(case: Case) -> Result:
    """Full production path — guardrails, emergency override, LLM, fallback."""
    state: dict[str, Any] = {
        "messages": [HumanMessage(content=case.message)],
        "language": "hi" if case.lang in ("hi", "hinglish") else "en",
    }
    intent = classify_intent_node(state)["intent"]
    return Result(case=case, predicted=intent, used_llm=bool(settings.OPENAI_API_KEY))


def predict_prompt(case: Case, client: Any) -> Result:
    """LLM only — deterministic layers bypassed, so the prompt is measured alone.

    An unparseable reply is recorded verbatim (prefixed ``?``) rather than
    silently coerced to the keyword fallback: for this mode, "the model did not
    return a usable label" is a finding, not something to paper over.
    """
    from app.ai.openai_params import chat_output_kwargs

    completion = client.chat.completions.create(
        model=settings.OPENAI_MODEL,
        messages=[
            {"role": "user", "content": prompts.INTENT_PROMPT.format(message=case.message[:200])}
        ],
        **chat_output_kwargs(reasoning_cap=256, classic_cap=5, classic_temp=0.0),
    )
    raw = (completion.choices[0].message.content or "").strip().lower()
    label = raw.split("\n")[0].strip()
    if label not in INTENT_LABELS:
        label = f"?{label or 'empty'}"
    return Result(case=case, predicted=label, used_llm=True)


# ── Metrics ──────────────────────────────────────────────────────────────────


def _rate(hits: int, total: int) -> float:
    return round(100.0 * hits / total, 1) if total else 0.0


def summarise(results: list[Result]) -> dict[str, Any]:
    """Per-label precision/recall/F1, per-language accuracy, confusion pairs."""
    total = len(results)
    correct = sum(1 for r in results if r.ok)

    by_lang: dict[str, list[Result]] = defaultdict(list)
    for r in results:
        by_lang[r.case.lang].append(r)

    labels = sorted({r.case.expected for r in results} | {r.predicted for r in results})
    per_label: dict[str, dict[str, Any]] = {}
    for label in labels:
        tp = sum(1 for r in results if r.case.expected == label and r.predicted == label)
        fp = sum(1 for r in results if r.case.expected != label and r.predicted == label)
        fn = sum(1 for r in results if r.case.expected == label and r.predicted != label)
        support = tp + fn
        if not support and not fp:
            continue
        precision = _rate(tp, tp + fp)
        recall = _rate(tp, support)
        f1 = round(2 * precision * recall / (precision + recall), 1) if precision + recall else 0.0
        per_label[label] = {
            "support": support, "precision": precision, "recall": recall, "f1": f1
        }

    confusion = Counter(
        (r.case.expected, r.predicted) for r in results if not r.ok
    )

    return {
        "total": total,
        "correct": correct,
        "accuracy": _rate(correct, total),
        "emergency_recall": per_label.get("emergency", {}).get("recall", 0.0),
        "by_language": {
            lang: {"total": len(rs), "accuracy": _rate(sum(1 for r in rs if r.ok), len(rs))}
            for lang, rs in sorted(by_lang.items())
        },
        "per_label": per_label,
        "confusion": [
            {"expected": e, "predicted": p, "count": c}
            for (e, p), c in confusion.most_common()
        ],
        "failures": [
            {
                "id": r.case.id, "lang": r.case.lang, "message": r.case.message,
                "expected": r.case.expected, "predicted": r.predicted, "note": r.case.note,
            }
            for r in results if not r.ok
        ],
    }


# ── Reporting ────────────────────────────────────────────────────────────────


def report(mode: str, summary: dict[str, Any]) -> None:
    print(f"\n{'=' * 68}")
    print(f"  {mode.upper()} MODE — {summary['correct']}/{summary['total']} "
          f"correct ({summary['accuracy']}%)")
    print("=" * 68)

    print("\n  By language")
    for lang, s in summary["by_language"].items():
        print(f"    {lang:10s}  {s['accuracy']:5.1f}%   (n={s['total']})")

    print("\n  Per label                 support   prec   recall     F1")
    for label, s in sorted(summary["per_label"].items()):
        marker = " *" if label == "emergency" else "  "
        print(f"  {marker}{label:22s} {s['support']:7d} {s['precision']:6.1f} "
              f"{s['recall']:8.1f} {s['f1']:6.1f}")
    print("    * emergency is the gating metric — see module docstring.")

    if summary["confusion"]:
        print("\n  Most common confusions")
        for c in summary["confusion"][:8]:
            print(f"    {c['expected']:16s} -> {c['predicted']:16s}  x{c['count']}")

    if summary["failures"]:
        print(f"\n  Failures ({len(summary['failures'])})")
        for f in summary["failures"]:
            print(f"    [{f['id']}] {f['lang']:8s} expected={f['expected']:14s} "
                  f"got={f['predicted']}")
            print(f"        {f['message']}")
            if f["note"]:
                print(f"        note: {f['note']}")


# ── Entry point ──────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Aria intent classification across EN / HI / Hinglish."
    )
    parser.add_argument(
        "--mode", choices=("graph", "prompt", "both"), default="graph",
        help="graph = production path (default); prompt = LLM alone; both = compare.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Evaluate only the first N cases.")
    parser.add_argument("--tag", default="", help="Only cases carrying this tag.")
    parser.add_argument(
        "--min-emergency-recall", type=float, default=100.0,
        help="Fail below this emergency recall %% (default 100).",
    )
    parser.add_argument(
        "--min-accuracy", type=float, default=0.0,
        help="Fail below this overall accuracy %% (default 0 = not enforced).",
    )
    parser.add_argument("--json", default="", help="Write the full report to this path.")
    parser.add_argument("--dry-run", action="store_true", help="Show the plan, call nothing.")
    args = parser.parse_args(argv)

    try:
        cases = load_cases()
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: could not load eval set: {exc}", file=sys.stderr)
        return 2

    if args.tag:
        cases = [c for c in cases if args.tag in c.tags]
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("error: no cases selected", file=sys.stderr)
        return 2

    has_key = bool(settings.OPENAI_API_KEY)
    print(f"Aria intent eval — {len(cases)} cases, model={settings.OPENAI_MODEL}, "
          f"api_key={'configured' if has_key else 'ABSENT'}")
    if not has_key:
        print("  NOTE: no OPENAI_API_KEY. graph mode measures the deterministic\n"
              "        floor (still useful); prompt mode will be skipped.")

    modes = ["graph", "prompt"] if args.mode == "both" else [args.mode]
    if "prompt" in modes:
        est = len(cases) * _TOKENS_PER_CALL
        print(f"  prompt mode will make {len(cases)} calls (~{est:,} input tokens)")

    if args.dry_run:
        print("\n  --dry-run: nothing called.")
        return 0

    client = None
    if "prompt" in modes and has_key:
        from openai import OpenAI

        client = OpenAI(api_key=settings.OPENAI_API_KEY)

    reports: dict[str, Any] = {}
    exit_code = 0

    for mode in modes:
        if mode == "prompt" and client is None:
            print("\n  prompt mode skipped (no API key).")
            continue

        results: list[Result] = []
        for case in cases:
            try:
                results.append(
                    predict_graph(case) if mode == "graph" else predict_prompt(case, client)
                )
            except Exception as exc:  # noqa: BLE001 — one bad call must not lose the run
                print(f"  [{case.id}] call failed: {exc}", file=sys.stderr)
                results.append(Result(case=case, predicted="?error", used_llm=mode == "prompt"))

        summary = summarise(results)
        reports[mode] = summary
        report(mode, summary)

        if summary["emergency_recall"] < args.min_emergency_recall:
            print(f"\n  FAIL: emergency recall {summary['emergency_recall']}% < "
                  f"{args.min_emergency_recall}% ({mode} mode)")
            exit_code = 1
        if summary["accuracy"] < args.min_accuracy:
            print(f"\n  FAIL: accuracy {summary['accuracy']}% < {args.min_accuracy}% "
                  f"({mode} mode)")
            exit_code = 1

    # The gap between the two modes is what the deterministic layer buys you.
    if "graph" in reports and "prompt" in reports:
        g, p = reports["graph"], reports["prompt"]
        print(f"\n{'=' * 68}")
        print("  DETERMINISTIC LAYER CONTRIBUTION (graph - prompt)")
        print("=" * 68)
        print(f"    overall accuracy   {p['accuracy']:5.1f}% -> {g['accuracy']:5.1f}%  "
              f"({g['accuracy'] - p['accuracy']:+.1f})")
        print(f"    emergency recall   {p['emergency_recall']:5.1f}% -> "
              f"{g['emergency_recall']:5.1f}%  "
              f"({g['emergency_recall'] - p['emergency_recall']:+.1f})")

    if args.json:
        Path(args.json).write_text(
            json.dumps({"model": settings.OPENAI_MODEL, "reports": reports}, indent=2,
                       ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"\n  report written to {args.json}")

    print(f"\n  exit={exit_code}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
