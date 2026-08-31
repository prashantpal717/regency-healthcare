"""In-process latency + error aggregation for the Aria-Voice heartbeat.

Pipecat already measures per-stage time-to-first-byte for STT, LLM and TTS
(``enable_metrics=True`` in ``bot.py``), but it only logs the numbers — they
died in the log file, so every ``voice_agent_health`` row the portal stored had
NULL latency columns and the Command Centre's Agent Health tab rendered em
dashes forever.

This module closes that gap in two halves:

    - :class:`LatencyMetricsObserver` — a Pipecat observer attached to the call
      pipeline that catches ``MetricsFrame`` / ``ErrorFrame`` and feeds them in.
    - :func:`snapshot` — read by ``server.py``'s heartbeat loop every 30s, in
      exactly the field names ``VoiceAgentHealthIn`` expects.

Design notes:
    - **Rolling window, never a lifetime average.** A latency number from an
      hour ago says nothing about the agent's health now. Samples older than
      ``VOICE_METRICS_WINDOW_SECS`` (default 15 min) are dropped, so between
      calls the tab honestly shows "—" (no recent calls) rather than a stale
      figure presented as current.
    - **Median, not mean.** One 12s outlier from a Sarvam socket reconnect
      would drag a mean far past the portal's 1500ms/3000ms alert thresholds
      and cry wolf. p50 is what the dashboard cards are asking for.
    - **Process-wide, not per-call.** The heartbeat is a process-level probe
      and calls are sporadic; aggregating across the window means a heartbeat
      landing just after a call still reports that call's real latency.
    - No lock: everything here runs on the single sidecar event loop (pipeline
      and heartbeat alike), and deque/append/popleft are atomic under the GIL.
    - Best-effort like the rest of the reporting path — nothing here may raise
      into the latency-critical audio loop.
"""

from __future__ import annotations

import math
import os
import statistics
import time
from collections import deque
from typing import Any, Optional

from loguru import logger
from pipecat.frames.frames import ErrorFrame, MetricsFrame
from pipecat.metrics.metrics import TTFBMetricsData
from pipecat.observers.base_observer import BaseObserver, FramePushed

#: How far back a sample stays relevant. 15 minutes keeps a call's real numbers
#: on the dashboard well after the caller hangs up (calls are sporadic — a
#: 1-minute window would show "—" almost always), while still going quiet
#: rather than reporting yesterday's latency as today's health.
_WINDOW_SECS = float(os.getenv("VOICE_METRICS_WINDOW_SECS", "900"))

#: Hard cap per stage so a pathological burst can't grow memory unbounded.
_MAX_SAMPLES = 200

#: Stage keys — the three latency columns on ``voice_agent_health``.
_STAGES = ("stt", "llm", "tts")

#: (timestamp, seconds) samples per stage, oldest first.
_samples: dict[str, deque[tuple[float, float]]] = {
    stage: deque(maxlen=_MAX_SAMPLES) for stage in _STAGES
}

#: Timestamps of pipeline ``ErrorFrame``s, and of completed agent turns (one
#: per LLM first-token measurement). Together these give the error rate.
_errors: deque[float] = deque(maxlen=_MAX_SAMPLES)
_turns: deque[float] = deque(maxlen=_MAX_SAMPLES)

#: Per-turn latch, drained by :func:`take_turn_latency` at each transcript
#: flush so the Command Centre's call drill-down can show the latency of the
#: individual agent turn (the rolling window above answers a different
#: question: how the agent is doing *right now*, across calls).
#:
#: FIRST sample of the turn wins, deliberately. Several TTS segments can play
#: in one turn (instant ack, "एक second…" filler, then the answer); the number
#: that means anything to a caller is the time to the first audio they hear,
#: not the last chunk. Same for the LLM: the first token of the answer.
_turn_latch: dict[str, Optional[int]] = {"llm": None, "tts": None}


def _prune(window: deque[Any], now: float, *, paired: bool) -> None:
    """Drop entries older than the window. ``paired`` deques hold tuples."""
    cutoff = now - _WINDOW_SECS
    while window:
        ts = window[0][0] if paired else window[0]
        if ts >= cutoff:
            break
        window.popleft()


def record_latency(stage: str, seconds: float) -> None:
    """Record one first-byte measurement for ``stage`` (``stt``/``llm``/``tts``).

    Rejects non-finite and negative values: Pipecat's STT path derives its
    start time by subtracting the VAD stop delay from a frame timestamp, which
    can in principle land ahead of the transcript's own timestamp and yield a
    negative "latency" that would silently poison the median.
    """
    if stage not in _samples:
        return
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        return
    now = time.time()
    _samples[stage].append((now, float(seconds)))
    _prune(_samples[stage], now, paired=True)
    if stage in _turn_latch and _turn_latch[stage] is None:
        _turn_latch[stage] = max(0, round(seconds * 1000))
    if stage == "llm":
        # One LLM first-token = one agent turn that actually produced speech.
        # This is the denominator the error rate is measured against.
        _turns.append(now)
        _prune(_turns, now, paired=False)


def record_error() -> None:
    """Record one pipeline error (an ``ErrorFrame`` from any processor)."""
    now = time.time()
    _errors.append(now)
    _prune(_errors, now, paired=False)


def _median_ms(stage: str, now: float) -> Optional[int]:
    """Median first-byte time for ``stage`` in whole ms, or None if no samples."""
    window = _samples[stage]
    _prune(window, now, paired=True)
    if not window:
        return None
    return max(0, round(statistics.median(value for _, value in window) * 1000))


def _error_rate(now: float) -> Optional[float]:
    """Errors as a fraction of (errors + completed agent turns) in the window.

    ``None`` when the window holds neither — no traffic is no signal, and the
    portal's alert thresholds must not fire on an idle agent. Zero errors
    across real turns is a genuine ``0.0``, which is the reading we want a
    healthy agent to show.
    """
    _prune(_errors, now, paired=False)
    _prune(_turns, now, paired=False)
    errors, turns = len(_errors), len(_turns)
    total = errors + turns
    if total == 0:
        return None
    return round(errors / total, 4)


def snapshot() -> dict[str, Any]:
    """Current window aggregates, keyed exactly as ``VoiceAgentHealthIn``.

    Never raises — a metrics bug must not stop the heartbeat that tells the
    Command Centre the agent is alive.
    """
    try:
        now = time.time()
        return {
            "sarvam_stt_latency_ms": _median_ms("stt", now),
            "sarvam_llm_ttft_ms": _median_ms("llm", now),
            "sarvam_tts_ttfb_ms": _median_ms("tts", now),
            "sarvam_error_rate": _error_rate(now),
        }
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(f"metrics snapshot failed (non-fatal): {exc}")
        return {}


def take_turn_latency() -> dict[str, Optional[int]]:
    """Drain the per-turn latch: the latency of the agent turn just completed.

    Returns ``{"llm_ttft_ms": …, "tts_ttfb_ms": …}`` (either may be None) and
    resets the latch, so a value is reported against exactly one turn and can
    never be double-counted onto a later one.

    Call this **synchronously** at the same point the transcript snapshot is
    taken — before the next turn's inference is pushed. The flush itself runs
    as a detached task, and reading the latch inside that task would race the
    new turn's first token.

    Known imprecision: replies produced without the LLM (booking state machine,
    emergency, closing) speak via ``TTSSpeakFrame`` and flush immediately, so
    their TTS first-byte is measured after the latch was drained and lands on
    the next agent turn. Their ``llm_ttft_ms`` is correctly None — no LLM ran.
    """
    latency = {
        "llm_ttft_ms": _turn_latch["llm"],
        "tts_ttfb_ms": _turn_latch["tts"],
    }
    _turn_latch["llm"] = None
    _turn_latch["tts"] = None
    return latency


def reset() -> None:
    """Clear every window. Test helper; not used on the call path."""
    for window in _samples.values():
        window.clear()
    _errors.clear()
    _turns.clear()
    _turn_latch["llm"] = None
    _turn_latch["tts"] = None


class LatencyMetricsObserver(BaseObserver):
    """Feeds Pipecat's own STT/LLM/TTS metrics into the module windows above.

    Stages are matched by the *processor instance name* captured at pipeline
    build time, not by class-name substrings: the brain is either OpenAI or
    Sarvam depending on ``VOICE_LLM_PROVIDER``, and the STT class is a local
    subclass — string matching would break on the next rename. Frames are
    deduplicated by id because ``on_push_frame`` fires once per hop and a
    single ``MetricsFrame`` is pushed through several processors.
    """

    #: Bound on the dedupe ledger — a long call pushes a lot of frames, and an
    #: unbounded id set would leak for the whole call.
    _SEEN_MAX = 4096

    def __init__(self, *, stt=None, llm=None, tts=None):
        super().__init__()
        self._stage_by_processor: dict[str, str] = {}
        for stage, service in (("stt", stt), ("llm", llm), ("tts", tts)):
            if service is not None:
                self._stage_by_processor[service.name] = stage
        self._seen_ids: set[int] = set()
        self._seen_order: deque[int] = deque()

    def _already_seen(self, frame_id: int) -> bool:
        """True if this frame was already counted on an earlier hop."""
        if frame_id in self._seen_ids:
            return True
        self._seen_ids.add(frame_id)
        self._seen_order.append(frame_id)
        while len(self._seen_order) > self._SEEN_MAX:
            self._seen_ids.discard(self._seen_order.popleft())
        return False

    async def on_push_frame(self, data: FramePushed):
        """Catch metrics/error frames. Swallows everything — observers run
        inline in the pipeline, so a raise here would break the live call."""
        frame = data.frame
        try:
            if isinstance(frame, MetricsFrame):
                if self._already_seen(frame.id):
                    return
                for item in frame.data:
                    if not isinstance(item, TTFBMetricsData):
                        continue
                    stage = self._stage_by_processor.get(item.processor)
                    if stage:
                        record_latency(stage, item.value)
            elif isinstance(frame, ErrorFrame):
                if self._already_seen(frame.id):
                    return
                record_error()
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"metrics observer error (non-fatal): {exc}")
