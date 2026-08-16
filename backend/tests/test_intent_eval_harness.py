"""Guards for the Aria intent eval set and its deterministic floor.

The harness itself (``scripts/eval_intent_classifier.py``) is a script, not a
test: ``--mode prompt`` costs money and needs an ``OPENAI_API_KEY``. But two
things it measures are free, deterministic, and worth failing CI over, so they
run here:

  - the eval set stays well-formed (a typo'd label would otherwise surface as a
    silent 0% for that label in every future report);
  - the *deterministic floor* — what patients get when OpenAI is unreachable —
    does not regress, with emergency recall pinned at 100%.

That second one is the point. Emergency escalation is the one intent whose
miss is not recoverable, and after the Phase-7 work it no longer depends on a
model being reachable or on the patient writing English. This test is what
keeps that true.
"""

from __future__ import annotations

import pytest

from scripts.eval_intent_classifier import load_cases, predict_graph, summarise


@pytest.fixture(scope="module")
def cases():
    return load_cases()


@pytest.fixture(scope="module")
def floor(cases):
    """Deterministic-path results over the whole eval set."""
    return summarise([predict_graph(c) for c in cases])


# ── Dataset integrity ────────────────────────────────────────────────────────


def test_eval_set_loads_and_validates(cases) -> None:
    # load_cases() raises on unknown labels and duplicate ids; this pins that
    # the shipped file actually passes those checks.
    assert len(cases) >= 60
    assert {c.lang for c in cases} == {"en", "hi", "hinglish"}


def test_every_intent_label_is_covered(cases) -> None:
    from app.aria.state import INTENT_LABELS

    covered = {c.expected for c in cases}
    missing = set(INTENT_LABELS) - covered
    assert not missing, f"eval set has no cases for: {sorted(missing)}"


def test_emergency_cases_span_all_three_languages(cases) -> None:
    langs = {c.lang for c in cases if c.expected == "emergency"}
    assert langs == {"en", "hi", "hinglish"}


# ── Deterministic floor ──────────────────────────────────────────────────────


def test_emergency_recall_is_total_without_an_api_key(floor) -> None:
    """The safety metric. Must hold with no model reachable at all.

    If this fails, some emergency phrasing stopped escalating — check the
    failure list for which language regressed before changing the threshold.
    """
    emergency = floor["per_label"]["emergency"]
    assert emergency["recall"] == 100.0, [
        f for f in floor["failures"] if f["expected"] == "emergency"
    ]


def test_emergency_precision_bounds_the_over_triggering_bias(floor) -> None:
    """The emergency list is deliberately broad; this stops it going unbounded.

    Precision below this floor means it has started swallowing ordinary
    booking/billing traffic, which is the cost side of that deliberate bias.
    """
    assert floor["per_label"]["emergency"]["precision"] >= 90.0


def test_deterministic_floor_accuracy_does_not_regress(floor) -> None:
    # 82.4% when the harness landed -> 93.2% with per-label Devanagari
    # vocabulary -> 96.3% once billing was ordered ahead of appointment. Pinned
    # a little below so ordinary dataset growth doesn't trip it, but a real
    # regression does.
    assert floor["accuracy"] >= 94.0, floor["failures"]


def test_money_questions_outrank_service_words(floor) -> None:
    """Billing must be checked before appointment, and stay bounded.

    "how much does a consultation cost" used to match "consult" and route to
    booking. The fix is an ordering rule, which is invisible in the source and
    trivial to undo by moving a block — so it is asserted on behaviour: every
    `ordering`-tagged case must land on its expected label, in both directions
    (price questions to billing, bare booking to appointment).
    """
    from scripts.eval_intent_classifier import load_cases, predict_graph

    ordering = [c for c in load_cases() if "ordering" in c.tags]
    assert ordering, "the ordering cases went missing from the eval set"
    wrong = [
        (r.case.id, r.case.message, r.case.expected, r.predicted)
        for r in map(predict_graph, ordering)
        if not r.ok
    ]
    assert not wrong, wrong


def test_devanagari_floor_does_not_regress(floor) -> None:
    """Hindi was the weakest script on the deterministic path; it no longer is.

    It sat at 61.9% while ``_keyword_intent_fallback`` carried Latin-script
    vocabulary for every label except emergency — romanised Hinglish matched
    those English keywords by accident, Devanagari could not. With per-label
    Devanagari tuples it reaches 100% on this set. Pinned high deliberately:
    the failure mode being guarded against is someone extending an English
    tuple and forgetting its Devanagari counterpart, which would show up here
    immediately.
    """
    assert floor["by_language"]["hi"]["accuracy"] >= 95.0, [
        f for f in floor["failures"] if f["lang"] == "hi"
    ]


def test_no_language_is_left_far_behind(floor) -> None:
    """Spread across scripts, not just the average.

    A high overall number can hide one script doing badly, which is exactly how
    the Hindi gap survived unnoticed until it was measured.
    """
    accuracies = [s["accuracy"] for s in floor["by_language"].values()]
    assert max(accuracies) - min(accuracies) <= 10.0, floor["by_language"]
