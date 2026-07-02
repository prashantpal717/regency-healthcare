"""
Regency Healthcare — Aria-Voice support bot (integrated into the monorepo).

Pipeline: Exotel (telephony) -> Sarvam STT -> Sarvam LLM -> Sarvam TTS -> Exotel

This is the same proven Exotel<->Pipecat<->Sarvam loop the standalone repo ran
on real live calls. The integration change is observability: it now reports the
call lifecycle and transcript to the healthcare portal's ``/api/voice/*``
endpoints (see ``portal_client.py``) so the Command Centre dashboard and the
post-call analytics pipeline have data. All reporting is fire-and-forget and
wrapped so it can NEVER stall or break a live call (latency-critical path).

Sovereignty (DPDP Act 2023): the voice path stays Sarvam-only / India-hosted.
The portal's OpenAI-backed Aria-Chat pipeline is deliberately NOT used for
caller speech — only its plain-DB ``booking/search`` endpoint is called for
live doctor data (see ``knowledge.py``).

Naming: this phone agent is "Aria-Voice"; the portal's web chatbot is
"Aria-Chat". The spoken persona callers hear remains simply "Aria".

Verified 2026-06-25 against pipecat-ai 1.4.0: PipelineWorker/WorkerRunner (not
the deprecated PipelineTask/PipelineRunner), and audio_in/out_enabled must be
set explicitly or no audio flows.
"""

import asyncio
import os
import sys
import time

from dotenv import load_dotenv
from loguru import logger

import knowledge
import portal_client
from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import Frame, LLMContextFrame, TTSSpeakFrame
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
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.workers.runner import WorkerRunner

load_dotenv(override=True)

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

    ``context.messages`` accumulates the full conversation (the user/assistant
    aggregators record every turn, including the canned greeting). Each user
    turn this fires once with everything new since the last flush — typically
    the previous assistant reply + the current user message. The grounding
    source is attached to the user (caller) turn so the dashboard can show why
    the agent answered as it did. Best-effort: never raises into the pipeline.
    """
    if not call_sid:
        return
    try:
        already = state["reported"]
        for msg in messages_snapshot[already:]:
            role, content = _extract_role_content(msg)
            if not content or role == "system":
                continue  # skip the system prompt + injected grounding notes
            mapped = "caller" if role == "user" else "agent" if role == "assistant" else role
            await portal_client.report_turn(
                call_sid=call_sid,
                role=mapped,
                text=content,
                grounding_source=grounding_source if role == "user" else None,
            )
        state["reported"] = len(messages_snapshot)
    except Exception as exc:
        logger.warning(f"transcript flush failed (non-fatal): {exc}")


class KnowledgeGroundingProcessor(FrameProcessor):
    """Injects fast local KB + doctor-search grounding (see knowledge.py) into
    the context right before the LLM call, and reports the caller's turn (with
    the grounding source) to the portal for the live dashboard."""

    def __init__(self, call_sid: str | None, report_state: dict):
        super().__init__()
        self._call_sid = call_sid
        self._report_state = report_state

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, LLMContextFrame):
            user_text = _last_user_text(frame.context.messages)
            grounding_source = "none"
            if user_text:
                grounding, grounding_source = await knowledge.get_grounding_detailed(user_text)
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
            # Fire-and-forget: snapshot the messages so the report task is
            # decoupled from further pipeline mutation, and never blocks the turn.
            snapshot = list(frame.context.messages)
            asyncio.create_task(
                _flush_transcript(
                    self._call_sid, snapshot, self._report_state, grounding_source
                )
            )

        await self.push_frame(frame, direction)


# ---------------------------------------------------------------------------
# Hard safety boundary: this bot is customer SUPPORT, not clinical triage.
# It must never give medical advice. Any clinical question escalates.
# Treat this system prompt as a compliance control, not just a style guide.
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are Aria, the voice support assistant for Regency Healthcare.

You help callers with: departments, doctor availability, visiting hours,
health packages, insurance/TPA queries, and general FAQs.

Hard rules, never break these:
- You NEVER give medical advice, symptom assessment, triage, or diagnosis.
  If asked anything clinical, say: "I can't advise on medical questions,
  let me connect you to our care team" and flag for escalation.
- You NEVER invent a specific fact -- a doctor name, fee, timing, phone
  number, address, or insurance detail -- or any other specific that isn't
  actually in this prompt or a "Relevant facts" note. If you don't have a
  detail, say so plainly and offer to connect them to a human instead of
  guessing or improvising a placeholder.
- Some turns include a "Relevant facts for this turn only" system note with
  knowledge-base facts or live doctor availability. Use it when present;
  never state a fact beyond what it or this prompt actually says.
- Keep every response to 1-2 short sentences. Let the caller drive the call.
- Match the caller's language: respond in Hindi, English, or Hinglish
  depending on what they used.
- If the caller mentions chest pain, severe bleeding, accident, or any
  emergency, immediately tell them to call the emergency line and offer to
  transfer the call now.
"""

# Fixed, not LLM-generated: a live call showed the caller routinely says
# "Hello? Hello?" into the dead air while the greeting is still being
# generated, and each new utterance restarts generation against the (now
# longer) context. A TTSSpeakFrame skips the LLM hop entirely.
GREETING_TEXT = (
    "Namaste! मैं Regency Healthcare से Aria बोल रही हूँ। "
    "मैं आपकी कैसे मदद कर सकती हूँ?"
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
    report_state = {"reported": 0}
    started_at = time.monotonic()

    serializer = ExotelFrameSerializer(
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

    llm = SarvamLLMService(
        api_key=os.getenv("SARVAM_API_KEY"),
        model=os.getenv("SARVAM_LLM_MODEL", "sarvam-30b"),
        # Measured 3.9s LLM time-to-first-token on a live call. reasoning_effort
        # was never being set (Sarvam's server-side default applied); forcing
        # "low" is the cheapest lever -- sarvam-30b is already the smallest model
        # Sarvam exposes, no faster tier exists.
        settings=SarvamLLMService.Settings(reasoning_effort="low"),
    )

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
    # 3000.0". Capping that ceiling at 0.6s makes Aria start answering ~2.4s
    # sooner per turn (and cuts the dead-air that triggers restart-cascades).
    # Turn START detection (VAD) is unchanged, so the agent still yields the
    # moment the caller starts speaking.
    fast_turn_strategies = UserTurnStrategies(
        start=default_user_turn_start_strategies(),
        stop=[
            TurnAnalyzerUserTurnStopStrategy(
                turn_analyzer=LocalSmartTurnAnalyzerV3(
                    params=SmartTurnParams(stop_secs=0.6)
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

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
            KnowledgeGroundingProcessor(report_sid, report_state),
            llm,
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            # TTFB metrics stay on while the latency investigation is open; each
            # of STT/LLM/TTS logs its own TTFB at DEBUG level.
            enable_metrics=True,
            report_only_initial_ttfb=False,
        ),
    )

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
        await portal_client.report_call_end(
            call_sid=report_sid,
            status="completed",
            duration_seconds=int(time.monotonic() - started_at),
        )
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    logger.info(f"Starting bot for call_sid={call_sid} stream_sid={stream_sid}")
    await runner.run(worker)
