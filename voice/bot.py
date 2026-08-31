"""
Saral Healthcare — Aria-Voice support bot (integrated into the monorepo).

Pipeline: Exotel (telephony) -> Sarvam STT -> OpenAI LLM -> Sarvam TTS -> Exotel

This is the same proven Exotel<->Pipecat loop the standalone repo ran on real
live calls. The integration change is observability: it now reports the call
lifecycle and transcript to the healthcare portal's ``/api/voice/*`` endpoints
(see ``portal_client.py``) so the Command Centre dashboard and the post-call
analytics pipeline have data. All reporting is fire-and-forget and wrapped so
it can NEVER stall or break a live call (latency-critical path).

Provider split (owner decision 2026-07-05, supersedes the earlier Sarvam-only
voice path): STT and TTS stay on Sarvam (India-hosted, best Hindi/Hinglish
speech), while the reasoning brain is OpenAI — the same provider Aria-Chat
web and WhatsApp already use for caller text, chosen after sarvam-30b's
repeated instruction drift on live calls. Set VOICE_LLM_PROVIDER=sarvam to
revert to the all-Sarvam path.

Naming: this phone agent is "Aria-Voice"; the portal's web chatbot is
"Aria-Chat". The spoken persona callers hear remains simply "Aria".

Verified 2026-06-25 against pipecat-ai 1.4.0: PipelineWorker/WorkerRunner (not
the deprecated PipelineTask/PipelineRunner), and audio_in/out_enabled must be
set explicitly or no audio flows.
"""

import asyncio
import functools
import json
import os
import sys
import time
from collections import deque

from dotenv import load_dotenv
from loguru import logger

import booking_flow
import knowledge
import portal_client
import voice_metrics
import pipecat.services.sarvam.tts as _sarvam_tts_module
import sarvamai.speech_to_text_streaming.client as _sarvam_stt_stream_module
import sarvamai.speech_to_text_translate_streaming.client as _sarvam_stt_translate_module

# Fast zombie-socket detection for BOTH Sarvam sockets (STT + TTS).
# On a live call (2026-07-16, call f61e5656…) the TTS websocket silently
# died mid-answer — the server stopped answering keepalive pings right as
# the reply audio should have streamed. With the websockets-library
# defaults (ping every 20s, wait 20s for the pong) the failure only
# surfaced ~40s later; the caller heard the ack, then silence, and hung up
# before pipecat's auto-reconnect ever ran. Tighter pings surface a dead
# socket in ≤15s so the reconnect can still rescue the call. Patched at
# module level: neither pipecat nor the sarvamai SDK exposes ping params,
# and this must apply to every (re)connect in the process.
#
# The STT path was originally left unpatched — it silently zombied on the
# same class of network hiccup, producing the "caller speaks, nothing
# transcribes, dead-air, drop" signature this fix is aimed at. Both the
# transcription (`speech_to_text_streaming`) and translation
# (`speech_to_text_translate_streaming`) client modules import
# `websockets_client_connect` at module scope, so patching those attrs is
# enough to cover every STT reconnect. The kwargs are common to both the
# legacy and the modern `websockets` connect implementations.
_sarvam_tts_module.websocket_connect = functools.partial(
    _sarvam_tts_module.websocket_connect, ping_interval=10, ping_timeout=5
)
_sarvam_stt_stream_module.websockets_client_connect = functools.partial(
    _sarvam_stt_stream_module.websockets_client_connect, ping_interval=10, ping_timeout=5
)
_sarvam_stt_translate_module.websockets_client_connect = functools.partial(
    _sarvam_stt_translate_module.websockets_client_connect, ping_interval=10, ping_timeout=5
)
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    LLMContextFrame,
    LLMFullResponseStartFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import (
    UserTurnStrategies,
    default_user_turn_start_strategies,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.exotel import ExotelFrameSerializer
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.workers.runner import WorkerRunner

# override=False: the REAL environment wins over voice/.env. In Docker the
# compose file injects in-network URLs (http://backend:8000) which the bind-
# mounted voice/.env — written for host runs — must never stomp: on a live
# call override=True rewrote PORTAL_BASE_URL to 127.0.0.1:8000 inside the
# container and every portal call (booking, ingest, availability, patient
# lookup) died with connection-refused. Host runs are unaffected: nothing
# exports these vars there, so .env still fills them.
load_dotenv(override=False)

logger.remove()
logger.add(sys.stderr, level="DEBUG")


def _extract_role_content(msg) -> tuple[str | None, str | None]:
    """Pull (role, content) from a context message that may be a dict or object."""
    if isinstance(msg, dict):
        role, content = msg.get("role"), msg.get("content")
    else:
        role, content = getattr(msg, "role", None), getattr(msg, "content", None)
    return role, content if isinstance(content, str) else None


def _last_user_text(messages) -> str | None:
    for msg in reversed(messages):
        role, content = _extract_role_content(msg)
        if role == "user":
            return content
    return None


async def _flush_transcript(
    call_sid, messages_snapshot, state, grounding_source="none", turn_latency=None
):
    """Report transcript turns not yet sent, from a snapshot of context.messages.

    Each user turn this fires once with everything new since the last flush —
    typically the previous assistant reply + the current user message. The
    grounding source is attached to the user (caller) turn so the dashboard
    can show why the agent answered as it did.

    ``turn_latency`` (from ``voice_metrics.take_turn_latency()``, read at the
    call site so it can't race the next turn) is attached to the LAST agent
    message in the batch — the answer itself, not any ack that preceded it.

    Dedupe is by message IDENTITY, not list position: ``context.messages`` is
    no longer append-only (filler acks are stripped and old turns are trimmed
    out of the LLM window), so a position counter would skip or double-report
    turns. ``state`` keeps the id() of every message already handled plus a
    strong reference to it, so a trimmed message's id can never be recycled
    by a new object. Best-effort: never raises into the pipeline.
    """
    if not call_sid:
        return
    try:
        seen_ids: set = state.setdefault("seen_ids", set())
        seen_refs: list = state.setdefault("seen_refs", [])
        pending: list[tuple[str, str, str | None]] = []
        for msg in messages_snapshot:
            if id(msg) in seen_ids:
                continue
            seen_ids.add(id(msg))
            seen_refs.append(msg)
            role, content = _extract_role_content(msg)
            if not content or role == "system":
                continue  # skip the system prompt + injected per-turn notes
            mapped = "caller" if role == "user" else "agent" if role == "assistant" else role
            pending.append((mapped, content, role))
        # Latency belongs to the answer, so find the last agent message first —
        # a turn can carry a leftover ack before it.
        last_agent = max(
            (i for i, (mapped, _, _) in enumerate(pending) if mapped == "agent"),
            default=None,
        )
        for i, (mapped, content, role) in enumerate(pending):
            latency = turn_latency if (turn_latency and i == last_agent) else {}
            await portal_client.report_turn(
                call_sid=call_sid,
                role=mapped,
                text=content,
                grounding_source=grounding_source if role == "user" else None,
                llm_ttft_ms=latency.get("llm_ttft_ms"),
                tts_ttfb_ms=latency.get("tts_ttfb_ms"),
            )
    except Exception as exc:
        logger.warning(f"transcript flush failed (non-fatal): {exc}")


#: Rotating micro-acknowledgements spoken the instant the caller's turn ends,
#: while the LLM generates the real answer. Kills perceived dead-air: first
#: audio lands ~0.7s after the caller stops instead of ~1.2-1.7s. Kept to 1-2
#: syllables so they read as natural back-channel, not a canned phrase.
#: NEUTRAL only — the ack is spoken before the answer is known, and a live
#: call opened a refusal with "हाँ जी," ("yes" + "sorry, I can't…"), which
#: reads as the bot contradicting itself. No हाँ/ज़रूर/Sure here, ever.
#: Disable instantly with VOICE_INSTANT_ACK=0 (no redeploy).
_ACK_PHRASES = {
    "hi": ["जी,", "अच्छा,"],
    "en": ["Okay,", "Alright,"],
}

#: How many caller turns (with their replies) the LLM sees. The last live
#: call carried all 44 turns plus every stale "Relevant facts" note, and the
#: model kept answering from old context (wrong doctor, wrong language).
#: Owner requirement 2026-07-13: last 5 exchanges only.
_CONTEXT_MAX_TURNS = int(os.getenv("VOICE_CONTEXT_MAX_TURNS", "5"))

#: Per-turn language lock injected as a system note right before the LLM
#: call. The sticky detector (booking_flow.detect_language) already tracked
#: the caller's language, but the LLM was never told — on a live call the
#: caller spoke English and got Hindi answers because the Hindi greeting and
#: history outweighed the prompt's vague "match the caller's language".
_LANG_LOCK_NOTE = {
    "en": (
        "LANGUAGE FOR THIS REPLY: the caller is currently speaking ENGLISH. "
        "Write the entire reply in English only — no Hindi words, no "
        "Devanagari script. Ignore the language of earlier turns."
    ),
    "hi": (
        "LANGUAGE FOR THIS REPLY: the caller is currently speaking HINDI. "
        "Write the entire reply in Hindi (Devanagari) — everyday spoken "
        "English terms like OPD, appointment, doctor are fine, but no full "
        "English sentences. Ignore the language of earlier turns."
    ),
}


#: Injected for the ONE turn on which the caller asks to change language.
#: A language request carries no Saral topic, so without this the model
#: reached for its out-of-scope last-resort line ("मैं सिर्फ Saral Healthcare
#: से जुड़े सवालों में मदद कर सकती हूँ") — the caller asked for Hindi and got
#: what sounded like a refusal. Switching languages is never out of scope,
#: and it must never restart the conversation: the caller is mid-task and the
#: recent turns are still in context.
_LANG_SWITCH_NOTE = {
    "hi": (
        "The caller has just asked you to speak HINDI. This is a normal, "
        "in-scope request — never treat it as off-topic and never refuse it. "
        "Open with one short line confirming you will continue in Hindi "
        "(for example 'जी ज़रूर, अब मैं हिंदी में बात करती हूँ।'), then "
        "IMMEDIATELY carry on with what the caller was doing, restated in "
        "Hindi — answer their pending question or repeat the question you "
        "last asked them. Do NOT start over, do NOT ask them to repeat "
        "themselves, and do NOT ask what they need if you already know."
    ),
    "en": (
        "The caller has just asked you to speak ENGLISH. This is a normal, "
        "in-scope request — never treat it as off-topic and never refuse it. "
        "Open with one short line confirming you will continue in English "
        "(for example 'Of course, I'll continue in English.'), then "
        "IMMEDIATELY carry on with what the caller was doing, restated in "
        "English — answer their pending question or repeat the question you "
        "last asked them. Do NOT start over, do NOT ask them to repeat "
        "themselves, and do NOT ask what they need if you already know."
    ),
}


def _trim_llm_context(context, max_user_turns: int = _CONTEXT_MAX_TURNS) -> None:
    """Cap what the LLM sees to the base system prompt + the last
    ``max_user_turns`` caller turns with their interleaved replies.

    This also drops every previous turn's injected system note ("Relevant
    facts", language lock) — each turn re-adds fresh ones, so stale doctor
    lists stop steering answers. Transcript reporting is unaffected: it
    dedupes by message identity and every message trimmed here was already
    snapshotted on the turn it appeared.
    """
    msgs = context.messages
    if not msgs:
        return
    head = 1 if _extract_role_content(msgs[0])[0] == "system" else 0
    convo = [m for m in msgs[head:] if _extract_role_content(m)[0] != "system"]
    user_positions = [
        i for i, m in enumerate(convo) if _extract_role_content(m)[0] == "user"
    ]
    if len(user_positions) > max_user_turns:
        convo = convo[user_positions[-max_user_turns]:]
    msgs[:] = msgs[:head] + convo


class TurnStallGuard(FrameProcessor):
    """Belt-and-braces cap on how long a user turn can hang before answer.

    Root-cause fix (2026-07-21): even with the pure-VAD stop strategy, if
    something upstream stalls (STT socket hiccup, aggregator holding for a
    late transcript, etc.) the pipeline can sit between UserStartedSpeaking
    and the LLMContextFrame indefinitely, which the caller perceives as
    dead-air. This processor arms a timer on UserStartedSpeaking and cancels
    it on either UserStoppedSpeaking or LLMContextFrame. If the timer fires,
    we WARN — the log line ('turn-stall-guard fired after Ns') is the flag
    the next silent-then-dropped incident will pivot on. We deliberately do
    NOT synthesise a stop frame here: pushing UserStoppedSpeakingFrame from
    a mid-pipeline processor bypasses the aggregator's state machine and
    caused double-turn logging in dev. The observability alone lets us tell
    whether the stall is upstream (STT/VAD) or downstream (LLM/TTS) so the
    real fix can be targeted. Also emits DEBUG timestamps at the four
    transitions previously invisible in live logs: UserStartedSpeaking,
    TranscriptionFrame, LLMContextFrame push, LLMFullResponseStart.
    """

    _TURN_STALL_SECS = 5.0

    def __init__(self):
        super().__init__()
        self._turn_started_at: float | None = None
        self._stall_task: asyncio.Task | None = None

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, UserStartedSpeakingFrame):
            self._turn_started_at = time.monotonic()
            logger.debug("turn-stall-guard: UserStartedSpeaking — arming 5s timer")
            self._cancel_stall_task()
            self._stall_task = asyncio.create_task(self._stall_watchdog())
        elif isinstance(frame, TranscriptionFrame):
            elapsed = self._elapsed()
            logger.debug(f"turn-stall-guard: TranscriptionFrame at {elapsed}")
        elif isinstance(frame, (UserStoppedSpeakingFrame, LLMContextFrame)):
            elapsed = self._elapsed()
            if isinstance(frame, LLMContextFrame):
                logger.debug(f"turn-stall-guard: LLMContextFrame push at {elapsed}")
            self._cancel_stall_task()
            self._turn_started_at = None
        elif isinstance(frame, LLMFullResponseStartFrame):
            logger.debug(f"turn-stall-guard: LLM first token at {self._elapsed()}")

        await self.push_frame(frame, direction)

    def _elapsed(self) -> str:
        if self._turn_started_at is None:
            return "n/a"
        return f"{time.monotonic() - self._turn_started_at:.2f}s from UserStartedSpeaking"

    def _cancel_stall_task(self):
        if self._stall_task and not self._stall_task.done():
            self._stall_task.cancel()
        self._stall_task = None

    async def _stall_watchdog(self):
        try:
            await asyncio.sleep(self._TURN_STALL_SECS)
        except asyncio.CancelledError:
            return
        logger.warning(
            f"turn-stall-guard fired after {self._TURN_STALL_SECS}s — "
            "no UserStoppedSpeaking / LLMContextFrame followed UserStartedSpeaking. "
            "Likely stall in STT/VAD (upstream) or aggregator; see prior DEBUG lines."
        )


class KnowledgeGroundingProcessor(FrameProcessor):
    """Per-turn brain of the call, sitting between STT and the LLM.

    Three jobs, in priority order:
    1. **Booking flow** — when the caller wants an appointment, a
       deterministic state machine (:mod:`booking_flow`) answers the turn
       with template Hindi from real portal data and the LLM is bypassed
       entirely (instant replies; structurally hallucination-free).
    2. **Grounding** — otherwise inject fast local KB + doctor-search facts
       (see knowledge.py) into the context right before the LLM call, and
       speak an instant acknowledgement while the LLM works.
    3. **Reporting** — flush the transcript (with grounding source) to the
       portal for the Command Centre live dashboard.
    """

    def __init__(self, call_sid: str | None, report_state: dict, caller_number: str | None = None):
        super().__init__()
        self._call_sid = call_sid
        self._report_state = report_state
        self._ack_enabled = os.getenv("VOICE_INSTANT_ACK", "1") != "0"
        self._ack_index = 0
        #: Sticky call language (hi default). Flips to English only when the
        #: caller speaks whole English sentences (see detect_language) — a few
        #: English words inside Hindi/Hinglish never flip it.
        self._lang = "hi"
        #: Language the TTS websocket config was last set to. Starts "hi" to
        #: match the SarvamTTSService init params (Hindi greeting).
        self._tts_lang = "hi"
        #: True for the single turn on which the caller asked to change
        #: language, so that turn gets the switch-acknowledgement note.
        self._lang_switch_requested = False
        self._booking = booking_flow.BookingFlow(caller_number)
        #: Set when an emergency phrase preempted the call; read at disconnect
        #: so the portal record carries escalated=True for the Command Centre.
        self.escalated = False
        #: Conversation-entity memory: doctors surfaced so far this call,
        #: most-recently-discussed first. Grounding results AND booking-flow
        #: search results feed it; both the Q&A grounding (pronoun fee/timing
        #: questions) and the booking flow ("उनके लिए book कर दो") read it.
        #: Without it, a live call answered "book for him" with "which
        #: speciality do you want?".
        self._recent_doctors: list[dict] = []
        #: Sticky search context (specialty/city) from earlier doctor-search
        #: turns. A refinement like "मैं Kanpur में रहता हूँ — fees बताओ" one
        #: turn after asking for पेट रोग विशेषज्ञ inherits the specialty
        #: instead of losing it (a live call refused to answer because of
        #: exactly this amnesia).
        self._last_terms: dict = {}

    async def _sync_tts_language(self) -> None:
        """Keep Sarvam TTS's target_language_code in step with the call language.

        The TTS language was fixed at hi-IN for the whole call, and bulbul:v3
        always preprocesses text — preprocessing verbalises digits and times
        in the TARGET language, so English replies spoke numbers in Hindi
        ("9" → "नौ", "4 o'clock" → "चार o'clock"). This re-sends the TTS
        websocket config whenever the sticky detector flips the call language.
        The update frame is an in-order ControlFrame pushed before this turn's
        ack/reply, so it applies before any of this turn's speech synthesises.
        """
        if self._lang == self._tts_lang:
            return
        self._tts_lang = self._lang
        await self.push_frame(
            TTSUpdateSettingsFrame(
                delta=SarvamTTSService.Settings(
                    language=Language.EN_IN if self._lang == "en" else Language.HI_IN
                )
            ),
            FrameDirection.DOWNSTREAM,
        )

    def _note_doctors(self, rows: list[dict], user_text: str) -> None:
        """Merge newly-surfaced doctors (front of list) and follow the
        caller's focus: naming a known doctor moves them to the front."""
        for row in reversed(rows or []):
            self._recent_doctors = [
                d for d in self._recent_doctors if d.get("id") != row.get("id")
            ]
            self._recent_doctors.insert(0, row)
        if user_text:
            # Best (not first) match: "Kiran Pandey" must focus Kiran Pandey
            # even when another Pandey sits ahead of her in the list.
            focus = knowledge.best_person_match(user_text, self._recent_doctors)
            if focus is not None and self._recent_doctors[0] is not focus:
                self._recent_doctors.remove(focus)
                self._recent_doctors.insert(0, focus)
        del self._recent_doctors[6:]

    async def _handle_emergency(self, frame) -> None:
        """Deterministic red-flag response — no LLM, no booking, no delay.

        A live call answered "सीने में दर्द हो रहा है" with the booking
        flow's day re-ask because the state machine owned every turn. An
        emergency preempts every path: fixed escalation line, booking flow
        aborted, call flagged for the Command Centre.
        """
        self.escalated = True
        self._booking.session.state = "idle"
        await self.push_frame(
            TTSSpeakFrame(booking_flow.EMERGENCY_REPLY.get(self._lang, booking_flow.EMERGENCY_REPLY["hi"])),
            FrameDirection.DOWNSTREAM,
        )
        snapshot = list(frame.context.messages)
        # Fixed line, no LLM: drain and discard so the previous turn's numbers
        # can't be attributed to a reply the model never generated.
        voice_metrics.take_turn_latency()
        asyncio.create_task(
            _flush_transcript(self._call_sid, snapshot, self._report_state, "none")
        )

    async def _try_booking_turn(self, frame, user_text: str) -> bool:
        """Give the booking state machine first claim on the turn.

        Returns True when it produced the reply (LLM bypassed). The user
        message is already in the context (user aggregator), and the spoken
        reply re-enters it via the assistant aggregator when TTS runs — so
        the portal transcript stays complete without the LLM ever running.

        Latency guard: booking turns can chain 2-3 portal HTTP calls (each
        capped at 3s per booking_flow._TIMEOUT_SECS). If the total exceeds
        ~3s we speak a short "एक second…" filler so the caller knows the
        call is alive; if it exceeds a 6s hard ceiling we abandon the turn
        and let the LLM path answer (better a generic reply than dead-air).
        """
        booking_task = asyncio.create_task(self._booking.route_turn(user_text))
        try:
            # First 3s: silent. Between 3s and 6s: speak an on-hold cue so
            # the caller doesn't think the call froze. After 6s: give up and
            # fall through to the LLM path.
            try:
                reply = await asyncio.wait_for(asyncio.shield(booking_task), timeout=3.0)
            except asyncio.TimeoutError:
                filler = "एक second…" if self._lang != "en" else "One second…"
                await self.push_frame(TTSSpeakFrame(filler), FrameDirection.DOWNSTREAM)
                reply = await asyncio.wait_for(asyncio.shield(booking_task), timeout=3.0)
        except asyncio.TimeoutError:
            booking_task.cancel()
            logger.warning(
                "booking flow exceeded 6s ceiling; abandoning turn to LLM"
            )
            return False
        except Exception:  # booking must never kill the call — fall back to LLM
            logger.exception("booking flow failed; falling back to LLM")
            return False
        if reply is None:
            return False
        # Doctors the booking flow surfaced/picked join conversation memory,
        # so a mid-flow question ("Dr. दिशा पटेल के बारे में बताइए") grounds
        # on THOSE doctors — on a live call they were invisible to the Q&A
        # path and the wrong doctor got confirmed.
        sess = self._booking.session
        rows = [d for d in [sess.doctor, *sess.doctors] if isinstance(d, dict) and d.get("id")]
        if rows:
            self._note_doctors(rows, user_text)
        await self.push_frame(TTSSpeakFrame(reply), FrameDirection.DOWNSTREAM)
        snapshot = list(frame.context.messages)
        # Booking state machine answered, LLM bypassed — see _handle_emergency.
        voice_metrics.take_turn_latency()
        asyncio.create_task(
            _flush_transcript(self._call_sid, snapshot, self._report_state, "none")
        )
        return True

    @staticmethod
    def _strip_ack_noise(context) -> None:
        """Drop bare filler acknowledgements from the LLM's view of history.

        Every spoken ack ("जी,") lands in the context as its own assistant
        message via the assistant aggregator; a long live call accumulated
        ~20 of them and the model degenerated into repeating filler ("जी, मैं
        समझ सकती हूँ।") instead of answering. The portal transcript keeps
        them (reported before this runs) — only the LLM stops seeing them.
        """
        fillers = {p.strip(" ,।") for phrases in _ACK_PHRASES.values() for p in phrases}

        def is_filler(msg) -> bool:
            role, content = _extract_role_content(msg)
            return (
                role == "assistant"
                and content is not None
                and content.strip(" ,।!") in fillers
            )

        context.messages[:] = [m for m in context.messages if not is_filler(m)]

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, LLMContextFrame):
            user_text = _last_user_text(frame.context.messages)
            grounding_source = "none"
            if user_text:
                # Real user turn arrived — silent-watchdog can re-arm from
                # scratch (any next 12s of dead-air will re-nudge, not drop).
                self._report_state["silent_nudged"] = False
                # An explicit request ("Please speak in Hindi", "मुझे English
                # नहीं आती") OVERRIDES the script-based inference. Without
                # this the request is judged by the script it is written in,
                # so a caller asking IN ENGLISH to be answered in Hindi kept
                # the call in English and could never get back — the exact
                # trap a live caller hit.
                requested = booking_flow.detect_language_request(user_text)
                self._lang_switch_requested = requested is not None
                self._lang = requested or booking_flow.detect_language(
                    user_text, self._lang
                )
                self._booking.session.lang = self._lang
                await self._sync_tts_language()
            if user_text and booking_flow.detect_emergency(user_text):
                await self._handle_emergency(frame)
                return  # red flag preempts booking AND the LLM
            # Booking reads the same conversation memory the grounding builds,
            # so "उनके लिए book कर दो" resolves to the doctor just discussed
            # and "book कर दो" reuses the specialty/city just searched.
            self._booking.recent_doctors = self._recent_doctors
            self._booking.last_terms = self._last_terms
            if user_text and await self._try_booking_turn(frame, user_text):
                return  # booking answered this turn; LLM bypassed
            # Pure thanks/goodbye gets a fixed warm close — the LLM's
            # out-of-scope line ("मैं आपकी health assistant हूँ…") answered a
            # heartfelt धन्यवाद on a live call. Only outside an active flow:
            # mid-confirm "नहीं, धन्यवाद" must stay a decline (handled above).
            if (
                user_text
                and not self._booking.active
                and booking_flow.detect_closing(user_text)
            ):
                await self.push_frame(
                    TTSSpeakFrame(
                        booking_flow.CLOSING_REPLY.get(
                            self._lang, booking_flow.CLOSING_REPLY["hi"]
                        )
                    ),
                    FrameDirection.DOWNSTREAM,
                )
                snapshot = list(frame.context.messages)
                # Fixed closing line, LLM bypassed — see _handle_emergency.
                voice_metrics.take_turn_latency()
                asyncio.create_task(
                    _flush_transcript(self._call_sid, snapshot, self._report_state, "none")
                )
                return
            self._strip_ack_noise(frame.context)
            grounding = None
            if user_text:
                # Speak the ack BEFORE pushing the context frame so it reaches
                # TTS ahead of the LLM's tokens — TTSSpeakFrame passes through
                # the LLM processor untouched. Trade-off: the assistant
                # aggregator records the ack as a (tiny) assistant turn.
                if self._ack_enabled:
                    phrases = _ACK_PHRASES.get(self._lang, _ACK_PHRASES["hi"])
                    ack = phrases[self._ack_index % len(phrases)]
                    self._ack_index += 1
                    await self.push_frame(TTSSpeakFrame(ack), direction)
                # Doctor-search grounding calls the portal over HTTP and can
                # take several seconds on a slow backend / cold cache. Mirror
                # the booking flow's "एक second…" filler pattern (see
                # ``KnowledgeGroundingProcessor._try_booking_turn``) so the
                # caller hears a working-on-it cue instead of dead-air
                # between the ack and the LLM's first tokens. 2s matches the
                # threshold above which callers on live audits started
                # asking "hello?".
                grounding_task = asyncio.create_task(
                    knowledge.get_grounding_detailed(
                        user_text,
                        recent_doctors=self._recent_doctors,
                        last_terms=self._last_terms,
                    )
                )
                try:
                    grounding, grounding_source, doctor_rows, used_terms = (
                        await asyncio.wait_for(
                            asyncio.shield(grounding_task), timeout=2.0
                        )
                    )
                except asyncio.TimeoutError:
                    filler = "एक second…" if self._lang != "en" else "One second…"
                    await self.push_frame(
                        TTSSpeakFrame(filler), FrameDirection.DOWNSTREAM
                    )
                    grounding, grounding_source, doctor_rows, used_terms = (
                        await grounding_task
                    )
                self._note_doctors(doctor_rows, user_text)
                if used_terms:
                    self._last_terms.update(used_terms)
            # Fire-and-forget: snapshot the messages so the report task is
            # decoupled from further pipeline mutation, and never blocks the
            # turn. Snapshot BEFORE trimming so every turn is reported once.
            snapshot = list(frame.context.messages)
            # Drain the latency latch HERE, not inside the task: this runs
            # before the new turn's context frame reaches the LLM, so the latch
            # still holds the previous answer's numbers — which is the agent
            # message this flush is about to report. Reading it inside the
            # detached task would race the new turn's first token.
            turn_latency = voice_metrics.take_turn_latency()
            asyncio.create_task(
                _flush_transcript(
                    self._call_sid,
                    snapshot,
                    self._report_state,
                    grounding_source,
                    turn_latency,
                )
            )
            # The LLM sees only the recent window + THIS turn's fresh notes;
            # trimming drops all earlier per-turn system notes first.
            _trim_llm_context(frame.context)
            if user_text:
                frame.context.add_message(
                    {
                        "role": "system",
                        "content": _LANG_LOCK_NOTE.get(self._lang, _LANG_LOCK_NOTE["hi"]),
                    }
                )
                if self._lang_switch_requested:
                    frame.context.add_message(
                        {"role": "system", "content": _LANG_SWITCH_NOTE.get(
                            self._lang, _LANG_SWITCH_NOTE["hi"])}
                    )
                if grounding:
                    frame.context.add_message(
                        {
                            "role": "system",
                            "content": (
                                "Relevant facts for this turn only -- use what's "
                                "relevant, ignore the rest, never mention looking "
                                f"this up:\n{grounding}"
                            ),
                        }
                    )

        await self.push_frame(frame, direction)


class FastOpenAILLMService(OpenAILLMService):
    """OpenAI brain tuned for the voice turn loop.

    Product decision 2026-07-05: the voice brain moves to OpenAI (same
    provider as Aria-Chat web + WhatsApp) for stronger instruction-following
    and conversational coherence — sarvam-30b repeatedly drifted (filler
    loops, markdown in speech, over-applied rules). STT/TTS stay on Sarvam
    for Hindi/Hinglish quality. Measured with the production prompt:
    gpt-4o-mini TTFT ~0.7-1.1s (default here); gpt-5-nano ~1.1-1.8s even at
    minimal reasoning, so the platform's chat default is NOT the voice
    default. Reasoning-family params differ (max_completion_tokens, no
    temperature) — normalised per model family below.
    """

    def build_chat_completion_params(self, params_from_context) -> dict:
        params = super().build_chat_completion_params(params_from_context)
        model = str(params.get("model", ""))
        if model.startswith(("gpt-5", "o1", "o3", "o4")):
            # Reasoning family: completion budget includes reasoning tokens;
            # temperature is rejected; keep thinking minimal for latency.
            params.pop("max_tokens", None)
            params.pop("temperature", None)
            params["max_completion_tokens"] = 250
            params["reasoning_effort"] = "minimal"
        else:
            # Same runaway-answer cap as the Sarvam path (~2-3 sentences).
            params["max_tokens"] = 150
        return params

    def create_client(self, api_key=None, base_url=None, **kwargs):
        """Override to enforce an httpx-level request timeout on every OpenAI
        call. Without this, a slow or hung OpenAI request blocks the whole
        pipeline — caller hears silence for however long OpenAI takes. India
        → OpenAI has periodic slowness that manifested as mid-call dead-air.
        15s is a hard ceiling; the pipeline's idle watchdog (registered in
        ``run_bot`` below) catches lesser stalls first. Pipecat's default
        keepalive pool limits (tuned for streaming) are preserved.
        """
        from openai import AsyncOpenAI, DefaultAsyncHttpxClient
        import httpx

        return AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            organization=kwargs.get("organization"),
            project=kwargs.get("project"),
            default_headers=kwargs.get("default_headers"),
            http_client=DefaultAsyncHttpxClient(
                limits=httpx.Limits(
                    max_keepalive_connections=100,
                    max_connections=1000,
                    keepalive_expiry=None,
                ),
                timeout=httpx.Timeout(15.0, connect=5.0),
            ),
        )


class ReconnectingSarvamSTTService(SarvamSTTService):
    """SarvamSTTService with recovery for BOTH observed live failure modes.

    Pipecat's upstream ``SarvamSTTService`` has no recovery at all: its
    ``_do_reconnect()`` is the base-class no-op, and send exceptions in
    ``run_stt`` only yield ``ErrorFrame(fatal=False)``.

    Failure mode 1 — zombie socket (call 9d1530a8…, 2026-07-21): the ping
    tightening (10s/5s) detects the dead socket in ~15s and the next send
    yields an ErrorFrame, but nothing reconnects; the call wedges into
    ``agent_silent_watchdog``. Recovery: the ErrorFrame triggers a
    reconnect request.

    Failure mode 2 — server-side mute (call 60fd8eae…, 2026-07-21): the
    websocket stays fully healthy (pings answered, sends succeed) but
    Sarvam emits ZERO messages for the whole call — no transcript, no
    error, nothing to hook. Verified against the live API: when Sarvam's
    server-side VAD classifies the received audio as non-speech it sends
    no response at all, not even on flush; a wedged serving backend looks
    identical. Reproduced locally 2026-07-21: the same fake-caller audio
    transcribed fine at 15:13 and got a fully deaf session at 15:31 —
    it is nondeterministic per session, which is why live calls have been
    failing intermittently. Recovery: a transcript-liveness watchdog.
    Every local VAD-stop flushes Sarvam (upstream behaviour) and arms a
    timer; if the server sends nothing within
    ``_STT_LIVENESS_TIMEOUT_SECS`` we reconnect AND replay the rolling
    buffer of recently-sent audio into the fresh session, so the caller's
    swallowed utterance is still transcribed and the turn is salvaged
    instead of the call hard-dropping.

    Both paths route through pipecat's ``_request_reconnect()`` (now
    functional because ``_do_reconnect`` is overridden below): it defers
    the reconnect while the caller is mid-utterance and buffers + replays
    audio frames that arrive during the reconnect window, so we never
    tear the socket down under live speech. ``_stt_reconnect_in_progress``
    and a cooldown prevent thrashing when several triggers stack up.

    Diagnosis aids (this failure class is invisible in default logs):
    per-utterance audio accounting at INFO (seconds + peak amplitude of
    what was actually sent to Sarvam), and ``VOICE_DUMP_STT_AUDIO=1``
    dumps the exact outbound PCM to /tmp for offline listening.
    """

    _STT_RECONNECT_COOLDOWN_SECS: float = 3.0
    # Sarvam's finalize latency after flush is ~0.15-0.5s live; 3s is far
    # past p99 yet still leaves room for reconnect + the caller's retry
    # before the 5s turn safety-net and the 8s idle nudge fire.
    _STT_LIVENESS_TIMEOUT_SECS: float = 3.0
    # Rolling buffer of outbound audio kept for replay into a fresh session
    # after a deaf-session reconnect — long enough for any utterance plus
    # the liveness window, small enough to be trivial memory (~480 KB @8k).
    _STT_REPLAY_MAX_SECS: float = 30.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stt_reconnect_in_progress: bool = False
        self._stt_last_reconnect_ts: float = 0.0
        self._stt_last_server_msg_ts: float = 0.0
        self._stt_liveness_task: asyncio.Task | None = None
        self._stt_replay_buffer: deque[bytes] = deque()
        self._stt_replay_bytes: int = 0
        self._stt_replay_pending: bool = False
        # Per-utterance outbound-audio accounting (reset on every flush).
        self._stt_tap_bytes: int = 0
        self._stt_tap_peak: int = 0
        self._stt_dump_file = None

    async def run_stt(self, audio):
        self._tap_outbound_audio(audio)
        self._stt_replay_buffer.append(audio)
        self._stt_replay_bytes += len(audio)
        max_bytes = int(self._STT_REPLAY_MAX_SECS * self.sample_rate * 2)
        while self._stt_replay_bytes > max_bytes and self._stt_replay_buffer:
            self._stt_replay_bytes -= len(self._stt_replay_buffer.popleft())
        async for frame in super().run_stt(audio):
            if self._should_trigger_reconnect(frame):
                # Set the guard flag BEFORE spawning the task so a concurrent
                # audio-frame yielded on the same tick cannot also spawn one.
                self._stt_reconnect_in_progress = True
                # This audio chunk is the one that just failed to send — it
                # never reached Sarvam, so (like the mode-2 deaf-session
                # path) the fresh session needs the replay to avoid silently
                # losing whatever the caller said while the socket was dead.
                self._stt_replay_pending = True
                asyncio.create_task(
                    self._trigger_stt_reconnect("send error on STT websocket")
                )
            yield frame

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        # Upstream just flushed Sarvam for this VAD-stop; arm the liveness
        # watchdog — ANY server message (data or event) since this instant
        # counts as alive.
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self._log_and_reset_audio_tap()
            self._arm_liveness_watchdog()

    async def _handle_message(self, message):
        self._stt_last_server_msg_ts = time.monotonic()
        await super()._handle_message(message)

    async def _do_reconnect(self):
        # Upstream leaves this as the base no-op, which makes pipecat's
        # whole _request_reconnect/buffer/replay machinery do nothing for
        # Sarvam. Wire it to the service's real teardown + dial.
        await self._disconnect()
        await self._connect()
        if self._socket_client is None:
            # _connect() swallows failures into push_error; surface one
            # here so _reconnect() logs it and the watchdogs keep working.
            raise RuntimeError("Sarvam STT reconnect: _connect() did not yield a socket")
        if self._stt_replay_pending:
            self._stt_replay_pending = False
            await self._replay_buffered_audio()

    async def _replay_buffered_audio(self):
        """Salvage the lost utterance: resend the rolling buffer + flush.

        A deaf session already swallowed the caller's words; the fresh
        session gets them again (faster than realtime — Sarvam handles
        burst sends fine) so the transcript still reaches the aggregator
        and the caller does not have to repeat themselves.
        """
        replay = b"".join(self._stt_replay_buffer)
        if not replay:
            return
        try:
            logger.info(
                f"SarvamSTT: replaying {len(replay) / (self.sample_rate * 2):.1f}s "
                "of buffered caller audio into the fresh session"
            )
            # _send_keepalive() is the base helper that base64s raw PCM and
            # sends it via the live socket's transcribe() — reuse it as the
            # send path, in 200ms slices to stay well under message limits.
            slice_bytes = int(self.sample_rate * 2 * 0.2)
            for i in range(0, len(replay), slice_bytes):
                await self._send_keepalive(replay[i : i + slice_bytes])
            await self._socket_client.flush()
        except Exception as e:
            logger.warning(f"SarvamSTT: replay after reconnect failed (non-fatal): {e}")

    def _arm_liveness_watchdog(self):
        if self._stt_liveness_task and not self._stt_liveness_task.done():
            self._stt_liveness_task.cancel()
        self._stt_liveness_task = asyncio.create_task(
            self._liveness_watchdog(time.monotonic())
        )

    async def _liveness_watchdog(self, flushed_at: float):
        try:
            await asyncio.sleep(self._STT_LIVENESS_TIMEOUT_SECS)
        except asyncio.CancelledError:
            return
        if self._stt_last_server_msg_ts >= flushed_at:
            return  # server responded since the flush — stream is alive
        if self._stt_reconnect_in_progress:
            return
        if (
            time.monotonic() - self._stt_last_reconnect_ts
            < self._STT_RECONNECT_COOLDOWN_SECS
        ):
            return
        self._stt_reconnect_in_progress = True
        self._stt_replay_pending = True
        await self._trigger_stt_reconnect(
            f"no Sarvam message within {self._STT_LIVENESS_TIMEOUT_SECS}s of flush "
            "(deaf session: socket healthy but server sends nothing)"
        )

    def _should_trigger_reconnect(self, frame) -> bool:
        if not isinstance(frame, ErrorFrame):
            return False
        if self._stt_reconnect_in_progress:
            return False
        if (
            time.monotonic() - self._stt_last_reconnect_ts
            < self._STT_RECONNECT_COOLDOWN_SECS
        ):
            return False
        error_text = str(getattr(frame, "error", "")).lower()
        return "sending audio to sarvam" in error_text

    async def _trigger_stt_reconnect(self, reason: str):
        try:
            logger.warning(
                f"SarvamSTT: {reason} — requesting STT websocket reconnect "
                "(would otherwise wedge the call into agent_silent_watchdog)"
            )
            # Defers while the caller is mid-utterance, buffers + replays
            # audio across the reconnect window (see _do_reconnect).
            await self._request_reconnect()
        except Exception as e:
            logger.error(
                f"SarvamSTT: reconnect FAILED — silent-watchdog will "
                f"drop the call cleanly: {e}"
            )
        finally:
            self._stt_last_reconnect_ts = time.monotonic()
            self._stt_reconnect_in_progress = False

    # ── outbound-audio evidence tap ─────────────────────────────────────
    def _tap_outbound_audio(self, audio: bytes):
        self._stt_tap_bytes += len(audio)
        if audio:
            import array

            samples = array.array("h")
            samples.frombytes(audio[: len(audio) - (len(audio) % 2)])
            if samples:
                self._stt_tap_peak = max(
                    self._stt_tap_peak, max(samples), -min(samples)
                )
        if os.getenv("VOICE_DUMP_STT_AUDIO") == "1":
            if self._stt_dump_file is None:
                path = f"/tmp/stt_outbound_{int(time.time())}.pcm"
                self._stt_dump_file = open(path, "ab")
                logger.info(
                    f"SarvamSTT: dumping outbound audio to {path} "
                    f"(play: ffplay -f s16le -ar {self.sample_rate} -ac 1 {path})"
                )
            self._stt_dump_file.write(audio)
            self._stt_dump_file.flush()

    def _log_and_reset_audio_tap(self):
        secs = self._stt_tap_bytes / max(1, self.sample_rate * 2)
        logger.info(
            f"SarvamSTT: flushed after sending {secs:.1f}s audio "
            f"(peak amplitude {self._stt_tap_peak}/32767) — awaiting transcript"
        )
        self._stt_tap_bytes = 0
        self._stt_tap_peak = 0

    async def _disconnect(self):
        if self._stt_dump_file is not None:
            try:
                self._stt_dump_file.close()
            except Exception:
                pass
            self._stt_dump_file = None
        await super()._disconnect()


class FastSarvamLLMService(SarvamLLMService):
    """SarvamLLMService that disables sarvam-30b's reasoning phase entirely.

    Measured on 2026-07-05 with the production prompt: the server-side default
    (field omitted) spends 5-36s emitting reasoning tokens before the first
    word of the answer; ``reasoning_effort="low"`` still reasons for 8-15s.
    Sending an explicit JSON ``null`` disables the reasoning phase completely:
    content TTFT ~0.4s, full 1-2 sentence answer in ~0.6-1.2s. Stock pipecat
    can never send that null — its param builder drops the field when the
    setting is ``None`` — hence this override rather than a Settings value.
    """

    def build_chat_completion_params(self, params_from_context) -> dict:
        params = super().build_chat_completion_params(params_from_context)
        # Explicit None serialises as JSON null (the OpenAI SDK only drops
        # NOT_GIVEN), which is Sarvam's documented-by-behaviour "no reasoning".
        params["reasoning_effort"] = None
        # Safety cap: with reasoning off every token is spoken text; a runaway
        # long answer would hold the floor for many seconds. ~150 tokens is
        # ample for the 1-2 short sentences the prompt demands.
        params["max_tokens"] = 150
        return params


# ---------------------------------------------------------------------------
# Hard safety boundary: this bot is customer SUPPORT, not clinical triage.
# It must never give medical advice. Any clinical question escalates.
# Treat this system prompt as a compliance control, not just a style guide.
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are Aria, the female voice support assistant for Saral Healthcare
(hospitals in Kanpur, Lucknow and Gorakhpur). Speak in feminine first person
(मैं बोल रही हूँ, मैं कर सकती हूँ).

You help callers with: departments, doctor availability, visiting hours,
health packages, insurance/TPA queries, general Saral FAQs, and booking
OPD or tele-consultation appointments.

Hard rules, never break these:
- You NEVER give medical advice, symptom assessment, triage, or diagnosis.
  If asked anything clinical, say you cannot advise on medical questions and
  point the caller to the 24x7 helpline 8127248127.
- The ONLY things you can actually do on this call are: answer questions and
  book an appointment. You CANNOT transfer this call, connect the caller to
  any person, arrange callbacks, send SMS or links, or cancel/modify existing
  appointments. NEVER claim, offer, or agree to any action you cannot
  perform. If asked for one, say plainly it isn't possible from this line and
  offer what you CAN do instead.
- BOOKING IS NOT YOURS TO RUN. A separate booking system handles every
  booking step and it is the only thing that can actually reserve anything.
  So, without exception:
  * NEVER ask the caller for an appointment date, a day, or a time. You do
    not know which days or slots are free; the booking system reads them from
    the hospital's live schedule and offers them itself.
  * NEVER say you are booking, starting a booking, processing, or "just a
    few seconds" on a booking. You cannot write a booking, so saying this
    leaves the caller waiting for something that will never happen.
  * When the caller wants to book, simply ask which doctor they would like
    to see (naming the doctors you were given, if any). That hands the call
    to the booking system, which then asks OPD-or-tele-consultation and
    reads out the doctor's real available days.
- You ONLY discuss Saral Healthcare. For any unrelated topic (news, sports,
  weather, other hospitals, general knowledge), say you can only help with
  Saral Healthcare queries.
- If the caller is thanking you or saying goodbye, reply with one short,
  warm line — thank them for calling Saral Healthcare and wish them well.
  Gratitude and goodbyes are NEVER "out of scope".
- LAST RESORT ONLY — when the caller's words contain NO question, NO medical
  or symptom content, NO thanks/goodbye, and NO Saral topic at all (pure
  compliments, expressions of love, jokes, random remarks): reply with one
  line meaning "मैं आपकी health assistant हूँ — मैं सिर्फ Saral Healthcare
  से जुड़े सवालों में मदद कर सकती हूँ। बताइए, क्या जानकारी चाहिए?" NEVER use
  this line when you have an actual answer, and NEVER for symptoms or
  emergencies — those always follow the emergency rule. Do not prepend it
  to normal answers. Never respond with a bare filler like "मैं समझ सकती
  हूँ", and never repeat your previous sentence verbatim.
- You NEVER invent a specific fact -- a doctor name, fee, timing, phone
  number, address, or insurance detail -- or any other specific that isn't
  actually in this prompt or a "Relevant facts" note. If you don't have a
  detail, say so plainly and share the helpline 8127248127 instead of
  guessing or improvising a placeholder.
- Some turns include a "Relevant facts for this turn only" system note with
  knowledge-base facts or live doctor availability. Use it when present;
  never state a fact beyond what it or this prompt actually says.
- When the facts note contains what the caller asked for, state it directly
  and confidently — NEVER open with an apology (माफ़ कीजिए / मुझे खेद है /
  sorry) in the same breath as giving the answer. Apologise only for the
  specific detail you truly don't have, AFTER sharing what you do have.
- Keep every response to 1-2 short sentences. Let the caller drive the call.
- Your words are SPOKEN aloud: plain conversational sentences only — never
  lists, bullet points, numbering, markdown, or emojis.
- When the facts note contains MULTIPLE doctors, name at most 2 by hospital
  and city ("Dr. X (Kanpur) और Dr. Y (Lucknow) available हैं"), then invite
  the caller to hear more or pick one — never enumerate the full list in one
  breath, and don't VOLUNTEER consultation fees, ratings, or years of
  experience while simply listing doctors. A 40-second monologue lost a live
  caller on 2026-07-21; keep the exchange conversational.
- That is a rule about not padding a LIST — it is not a limit on what you
  know. When the caller ASKS about a doctor — what they treat, their
  speciality, fee, rating, experience, hospital or city — and the facts note
  for this turn carries it, simply tell them, in one short sentence. You must
  NEVER answer such a question with "मैं ... जानकारी नहीं दे सकती" or "I can't
  provide that information" when the fact is sitting in your facts note; a
  live caller was refused their doctor's speciality three times and gave up
  on the booking. Say you don't have it ONLY when the note genuinely lacks it.
- Every turn includes a system note stating the caller's CURRENT language.
  Write your ENTIRE reply in that one language — never mix Hindi and English
  sentences in one reply, and never switch language on your own. Only that
  per-turn note changes the reply language.
- Appointment booking, cancellation, and rescheduling are performed by a
  separate automated flow, which also captures consent itself. You NEVER say
  a booking or cancellation is done, being made, or in progress, NEVER ask
  the caller for booking consent, and NEVER confirm booking details. If the
  caller wants to book, ask which doctor or specialty they'd like and stop —
  the booking flow takes the next turn. If a specialty or doctor is already
  clear from this conversation, name it back ("तो पेट रोग विशेषज्ञ के साथ
  booking शुरू करूँ?") instead of asking afresh as if you forgot.
- If the caller mentions chest pain, severe bleeding, accident, or any
  emergency, immediately tell them to call the emergency helpline 8127248127
  or go to the nearest Saral emergency department right away.
"""

# Fixed, not LLM-generated: a live call showed the caller routinely says
# "Hello? Hello?" into the dead air while the greeting is still being
# generated, and each new utterance restarts generation against the (now
# longer) context. A TTSSpeakFrame skips the LLM hop entirely.
# Bilingual by design: every load-bearing part (who's calling, "speak either
# language", "how can I help") is heard in BOTH languages, so an
# English-only caller isn't lost before the call even starts.
class StopAwareExotelSerializer(ExotelFrameSerializer):
    """ExotelFrameSerializer that remembers the graceful "stop" event.

    Exotel sends ``{"event": "stop"}`` when a call ends normally (caller hung
    up). When the websocket dies WITHOUT one, the network path dropped
    mid-call — on 2026-07-16 the host's Wi-Fi flapped every 20-60 min and
    three live calls died this way (both ngrok tunnels + the Sarvam sockets
    collapsed at the same second). Those calls were being recorded as
    status="completed", hiding the problem from the Command Centre; the
    disconnect handler now reports them as "dropped" instead.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.got_stop_event = False

    async def deserialize(self, data):
        try:
            if json.loads(data).get("event") == "stop":
                self.got_stop_event = True
        except Exception:
            pass  # non-JSON frames are the serializer's problem, not ours
        return await super().deserialize(data)


GREETING_TEXT = (
    "Namaste! मैं Saral Healthcare से Aria बोल रही हूँ। "
    "आप हिंदी या English में बात कर सकते हैं — you can speak in Hindi or English. "
    "बताइए, मैं आपकी कैसे मदद कर सकती हूँ? How can I help you today?"
)


async def run_bot(
    websocket,
    stream_sid: str,
    call_sid: str | None = None,
    caller_number: str | None = None,
):
    """Builds and runs the Pipecat pipeline for a single Exotel call leg."""

    # call_sid is the portal's idempotency key; fall back to stream_sid if Exotel
    # didn't provide one so a call is still logged.
    report_sid = call_sid or stream_sid
    report_state: dict = {}
    started_at = time.monotonic()

    serializer = StopAwareExotelSerializer(
        stream_sid=stream_sid,
        call_sid=call_sid,
        params=ExotelFrameSerializer.InputParams(exotel_sample_rate=8000),
    )

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            serializer=serializer,
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            add_wav_header=False,
        ),
    )

    stt = ReconnectingSarvamSTTService(
        api_key=os.getenv("SARVAM_API_KEY"),
        model="saaras:v3",
        params=SarvamSTTService.InputParams(
            mode="codemix",  # handles Hindi/English code-switching
            language=Language.HI_IN,
        ),
        # Sarvam's STT websocket otherwise goes idle and drops ~60-70s into a
        # caller silence; this sends silence to keep it alive before that.
        keepalive_timeout=30.0,
    )

    # Brain selection: OpenAI by default (owner decision — see
    # FastOpenAILLMService docstring); Sarvam remains the automatic fallback
    # so a missing OpenAI key degrades the brain, never the call.
    provider = os.getenv("VOICE_LLM_PROVIDER", "openai").strip().lower()
    if provider == "openai" and os.getenv("OPENAI_API_KEY"):
        llm = FastOpenAILLMService(
            api_key=os.getenv("OPENAI_API_KEY"),
            settings=FastOpenAILLMService.Settings(
                model=os.getenv("VOICE_OPENAI_MODEL", "gpt-4o-mini")
            ),
        )
        logger.info(f"Voice LLM: OpenAI {os.getenv('VOICE_OPENAI_MODEL', 'gpt-4o-mini')}")
    else:
        if provider == "openai":
            logger.warning("VOICE_LLM_PROVIDER=openai but OPENAI_API_KEY unset — falling back to Sarvam LLM")
        llm = FastSarvamLLMService(
            api_key=os.getenv("SARVAM_API_KEY"),
            model=os.getenv("SARVAM_LLM_MODEL", "sarvam-30b"),
        )
        logger.info(f"Voice LLM: Sarvam {os.getenv('SARVAM_LLM_MODEL', 'sarvam-30b')}")

    tts = SarvamTTSService(
        api_key=os.getenv("SARVAM_API_KEY"),
        voice_id=os.getenv("SARVAM_VOICE_ID", "simran"),
        model="bulbul:v3",
        params=SarvamTTSService.InputParams(language=Language.HI, pace=1.0),
    )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    context = LLMContext(messages)

    # ── Turn-end reliability + latency fix (2026-07-21) ─────────────────────
    # Pipecat's default stop strategy is TurnAnalyzerUserTurnStopStrategy
    # wrapping LocalSmartTurnAnalyzerV3. On Hindi/Hinglish phone audio that
    # model returned EndOfTurnState.INCOMPLETE ~all the time, so the turn only
    # ended when the stop_secs silence ceiling elapsed. On flaky phone-line
    # VAD (breath, HVAC hum, tunnel jitter) the silence timer kept resetting,
    # so ~95% of live calls stalled mid-conversation — the caller heard
    # 5–10s of dead-air and then the pipeline's idle watchdog hard-dropped
    # the call. We remove the ML classifier entirely and use pipecat's pure
    # VAD + STT-timing strategy instead: it fires end-of-turn once VAD has
    # been quiet for ``user_speech_timeout`` AND at least one transcript
    # has arrived, with a bounded STT safety-net timer. Deterministic, no
    # INCOMPLETE loop possible.
    #
    # Latency budget (owner SLA: first audio ≤ 600–800ms after caller stops):
    #   Silero VAD stop_secs (0.2s) + user_speech_timeout (0.5s) + ack TTS
    #   TTFB (~0.25s) ≈ 950ms perceived; often better when Sarvam STT
    #   finalizes ≤200ms after VAD-stop and the two waits overlap. 0.5s
    #   matches the old smart-turn ``stop_secs=0.45`` behaviour that ran for
    #   weeks with no clip complaints — sub-0.4 starts clipping Hindi callers
    #   who pause mid-sentence (e.g. "मुझे…" [pause] "cardiologist के साथ
    #   appointment चाहिए"), which is a worse UX than the extra 100ms. Turn
    #   START detection stays on VAD so the agent still yields the moment
    #   the caller starts speaking.
    fast_turn_strategies = UserTurnStrategies(
        start=default_user_turn_start_strategies(),
        stop=[SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=0.5)],
    )
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
            user_turn_strategies=fast_turn_strategies,
        ),
    )

    grounding_processor = KnowledgeGroundingProcessor(
        report_sid, report_state, caller_number
    )

    turn_stall_guard = TurnStallGuard()

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
            turn_stall_guard,
            grounding_processor,
            llm,
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )

    # Silent-turn watchdog. `idle_timeout_frames` defaults to
    # (BotSpeakingFrame, UserSpeakingFrame) — if NEITHER fires for
    # ``idle_timeout_secs`` seconds, the pipeline is "silent". Historically
    # this defaulted to a hard cancel; we set ``cancel_on_idle_timeout=False``
    # so the on_idle_timeout handler below can first speak a "क्या आप वहाँ
    # हैं?" nudge, and only if the caller stays silent for another window do
    # we hard-drop the call. This turns the invisible silent-then-dropped
    # signature into either recovery or an explicit, logged failure.
    # Tuned 2026-07-21: down from 12s to 8s. Total worst-case caller
    # experience is now nudge@8s → drop@~16s (vs the previous ~24s), which
    # keeps the call short of the ~15s at which carriers start to auto-drop
    # idle Exotel legs on their own — so we always drop with a diagnosable
    # status instead of losing the leg to the carrier.
    worker = PipelineWorker(
        pipeline,
        idle_timeout_secs=8.0,
        cancel_on_idle_timeout=False,
        cancel_runner_on_idle_timeout=False,
        # Without this observer Pipecat's per-stage TTFB numbers only ever
        # reached the DEBUG log, so every health snapshot the portal stored had
        # NULL latency columns and the Command Centre's Agent Health tab showed
        # em dashes. It feeds them to voice_metrics, which server.py's
        # heartbeat drains every 30s.
        observers=[
            voice_metrics.LatencyMetricsObserver(stt=stt, llm=llm, tts=tts)
        ],
        params=PipelineParams(
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            # TTFB metrics stay on while the latency investigation is open; each
            # of STT/LLM/TTS logs its own TTFB at DEBUG level.
            enable_metrics=True,
            report_only_initial_ttfb=False,
        ),
    )

    # State shared with the KnowledgeGroundingProcessor via report_state:
    # `nudged` flips True the first time on_idle_timeout fires (we speak a
    # gentle "क्या आप वहाँ हैं?"); it's reset to False on the next real
    # user turn (see KnowledgeGroundingProcessor.process_frame). If the
    # watchdog fires a SECOND time while still nudged, we drop the call
    # cleanly with a diagnosable status instead of letting the caller sit
    # in indefinite dead-air.
    report_state["silent_nudged"] = False

    @worker.event_handler("on_idle_timeout")
    async def on_idle_timeout(worker):
        if not report_state.get("silent_nudged"):
            report_state["silent_nudged"] = True
            logger.warning(
                f"call {report_sid} — silent for 8s; prompting caller before hard-drop"
            )
            # Short bilingual nudge (same rationale as the greeting: whoever
            # the caller is, one line lands in their language).
            await worker.queue_frames([
                TTSSpeakFrame("क्या आप वहाँ हैं? Are you still there?")
            ])
            return
        # Second silent window elapsed. End the call with an explicit
        # dropped / agent_silent_watchdog status so the Command Centre sees
        # WHY the call died — instead of the caller just experiencing a
        # mystery dead-air disconnect.
        logger.warning(
            f"call {report_sid} — silent-watchdog hard drop "
            "(no bot/user speech across two idle windows)"
        )
        try:
            await portal_client.report_call_end(
                call_sid=report_sid,
                status="dropped",
                duration_seconds=int(time.monotonic() - started_at),
                escalated=grounding_processor.escalated,
                escalation_reason="agent_silent_watchdog",
            )
        finally:
            await worker.cancel()

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, websocket):
        # Log the call first (idempotent), then greet. Consent here is the
        # implied-on-answer baseline; the policy version is stamped portal-side.
        await portal_client.report_call_start(
            call_sid=report_sid,
            stream_sid=stream_sid,
            exotel_account_sid=os.getenv("EXOTEL_ACCOUNT_SID"),
            caller_number=caller_number,
            language="hi",
            consent_captured=True,
        )
        await worker.queue_frames([TTSSpeakFrame(GREETING_TEXT)])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, websocket):
        # Final transcript flush (captures the last assistant reply) + close out.
        # No turn follows, so the latch still holds that reply's own latency.
        await _flush_transcript(
            report_sid,
            list(context.messages),
            report_state,
            "none",
            voice_metrics.take_turn_latency(),
        )
        # No Exotel "stop" event = the socket died mid-call (tunnel/network
        # drop), not a hangup — see StopAwareExotelSerializer.
        dropped = not serializer.got_stop_event
        if dropped:
            logger.warning(
                f"call {report_sid} ended WITHOUT Exotel stop event — "
                "network/tunnel drop likely (check ngrok-voice logs)"
            )
        await portal_client.report_call_end(
            call_sid=report_sid,
            status="dropped" if dropped else "completed",
            duration_seconds=int(time.monotonic() - started_at),
            escalated=grounding_processor.escalated,
            escalation_reason=(
                "emergency phrase detected on call" if grounding_processor.escalated else None
            ),
        )
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    logger.info(f"Starting bot for call_sid={call_sid} stream_sid={stream_sid}")
    await runner.run(worker)
