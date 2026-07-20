"""
Regency Healthcare — Aria-Voice support bot (integrated into the monorepo).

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

from dotenv import load_dotenv
from loguru import logger

import booking_flow
import knowledge
import portal_client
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
from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import (
    Frame,
    LLMContextFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.turns.user_turn_strategies import (
    TurnAnalyzerUserTurnStopStrategy,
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


async def _flush_transcript(call_sid, messages_snapshot, state, grounding_source="none"):
    """Report transcript turns not yet sent, from a snapshot of context.messages.

    Each user turn this fires once with everything new since the last flush —
    typically the previous assistant reply + the current user message. The
    grounding source is attached to the user (caller) turn so the dashboard
    can show why the agent answered as it did.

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
        for msg in messages_snapshot:
            if id(msg) in seen_ids:
                continue
            seen_ids.add(id(msg))
            seen_refs.append(msg)
            role, content = _extract_role_content(msg)
            if not content or role == "system":
                continue  # skip the system prompt + injected per-turn notes
            mapped = "caller" if role == "user" else "agent" if role == "assistant" else role
            await portal_client.report_turn(
                call_sid=call_sid,
                role=mapped,
                text=content,
                grounding_source=grounding_source if role == "user" else None,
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
                self._lang = booking_flow.detect_language(user_text, self._lang)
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
                grounding, grounding_source, doctor_rows, used_terms = (
                    await knowledge.get_grounding_detailed(
                        user_text,
                        recent_doctors=self._recent_doctors,
                        last_terms=self._last_terms,
                    )
                )
                self._note_doctors(doctor_rows, user_text)
                if used_terms:
                    self._last_terms.update(used_terms)
            # Fire-and-forget: snapshot the messages so the report task is
            # decoupled from further pipeline mutation, and never blocks the
            # turn. Snapshot BEFORE trimming so every turn is reported once.
            snapshot = list(frame.context.messages)
            asyncio.create_task(
                _flush_transcript(
                    self._call_sid, snapshot, self._report_state, grounding_source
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
SYSTEM_PROMPT = """You are Aria, the female voice support assistant for Regency Healthcare
(hospitals in Kanpur, Lucknow and Gorakhpur). Speak in feminine first person
(मैं बोल रही हूँ, मैं कर सकती हूँ).

You help callers with: departments, doctor availability, visiting hours,
health packages, insurance/TPA queries, general Regency FAQs, and booking
OPD or tele-consultation appointments.

Hard rules, never break these:
- You NEVER give medical advice, symptom assessment, triage, or diagnosis.
  If asked anything clinical, say you cannot advise on medical questions and
  point the caller to the 24x7 helpline 9228052805.
- The ONLY things you can actually do on this call are: answer questions and
  book an appointment. You CANNOT transfer this call, connect the caller to
  any person, arrange callbacks, send SMS or links, or cancel/modify existing
  appointments. NEVER claim, offer, or agree to any action you cannot
  perform. If asked for one, say plainly it isn't possible from this line and
  offer what you CAN do instead.
- You ONLY discuss Regency Healthcare. For any unrelated topic (news, sports,
  weather, other hospitals, general knowledge), say you can only help with
  Regency Healthcare queries.
- If the caller is thanking you or saying goodbye, reply with one short,
  warm line — thank them for calling Regency Healthcare and wish them well.
  Gratitude and goodbyes are NEVER "out of scope".
- LAST RESORT ONLY — when the caller's words contain NO question, NO medical
  or symptom content, NO thanks/goodbye, and NO Regency topic at all (pure
  compliments, expressions of love, jokes, random remarks): reply with one
  line meaning "मैं आपकी health assistant हूँ — मैं सिर्फ Regency Healthcare
  से जुड़े सवालों में मदद कर सकती हूँ। बताइए, क्या जानकारी चाहिए?" NEVER use
  this line when you have an actual answer, and NEVER for symptoms or
  emergencies — those always follow the emergency rule. Do not prepend it
  to normal answers. Never respond with a bare filler like "मैं समझ सकती
  हूँ", and never repeat your previous sentence verbatim.
- You NEVER invent a specific fact -- a doctor name, fee, timing, phone
  number, address, or insurance detail -- or any other specific that isn't
  actually in this prompt or a "Relevant facts" note. If you don't have a
  detail, say so plainly and share the helpline 9228052805 instead of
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
  emergency, immediately tell them to call the emergency helpline 9228052805
  or go to the nearest Regency emergency department right away.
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
    "Namaste! मैं Regency Healthcare से Aria बोल रही हूँ। "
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

    stt = SarvamSTTService(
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

    # ── Turn-end latency fix ────────────────────────────────────────────────
    # Pipecat's default user-turn STOP strategy is the smart-turn ML model
    # (LocalSmartTurnAnalyzerV3) with stop_secs=3.0. On Hindi/Hinglish speech
    # that model almost always returns INCOMPLETE, so every turn fell back to
    # the full 3-second silence ceiling BEFORE the LLM was even called — logged
    # on the live call as "End of Turn complete due to stop_secs. Silence in ms:
    # 3000.0". Capping that ceiling makes Aria start answering seconds sooner
    # per turn (and cuts the dead-air that triggers restart-cascades). 0.45s
    # is the demo tuning: sub-0.4 starts clipping callers who pause mid-
    # sentence in Hindi; raise toward 0.8 if live calls show cut-offs.
    # Turn START detection (VAD) is unchanged, so the agent still yields the
    # moment the caller starts speaking.
    fast_turn_strategies = UserTurnStrategies(
        start=default_user_turn_start_strategies(),
        stop=[
            TurnAnalyzerUserTurnStopStrategy(
                turn_analyzer=LocalSmartTurnAnalyzerV3(
                    params=SmartTurnParams(stop_secs=0.45)
                )
            )
        ],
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

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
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
    # we hard-drop the call (see _silent_watchdog_task). This turns the
    # invisible silent-then-dropped signature into either recovery or an
    # explicit, logged failure.
    worker = PipelineWorker(
        pipeline,
        idle_timeout_secs=12.0,
        cancel_on_idle_timeout=False,
        cancel_runner_on_idle_timeout=False,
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
                f"call {report_sid} — silent for 12s; prompting caller before hard-drop"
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
        await _flush_transcript(report_sid, list(context.messages), report_state)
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
