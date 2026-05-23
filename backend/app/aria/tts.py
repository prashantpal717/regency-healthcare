"""OpenAI TTS-1 wrapper for Aria voice responses.

Why ``tts-1`` instead of ``tts-1-hd``?
    Latency on ``tts-1`` is ~1 s for short utterances vs ~3-5 s on the HD
    model, with ~half the per-character cost. Voice chat is brittle to
    perceived lag — losing fidelity for snappiness is the right trade for
    a customer-support bot.

Output contract
---------------
Returns a base64-encoded MP3 string so the response can be embedded directly
in the JSON envelope and decoded client-side without a second round trip.
On failure the wrapper returns the empty string so the chat still works
silently (the text reply is unaffected).
"""

from __future__ import annotations

import base64
from typing import Optional


TTS_MODEL = "tts-1"
TTS_VOICE = "nova"          # warm, professional female voice
TTS_MAX_CHARS = 500         # caps cost + latency per request


def text_to_speech(text: str, client: Optional[object]) -> str:
    """Convert ``text`` to a base64-encoded MP3 string.

    Parameters
    ----------
    text
        Plain text to synthesise. Truncated to ``TTS_MAX_CHARS`` so a
        runaway LLM response can't blow the TTS bill.
    client
        OpenAI client instance, or ``None`` to disable TTS gracefully.

    Returns
    -------
    str
        Base64 MP3 payload, or empty string on any failure / when client is
        None. The frontend treats empty as "no audio" — no error UI.
    """
    if client is None or not text.strip():
        return ""

    truncated = text[:TTS_MAX_CHARS]
    try:
        response = client.audio.speech.create(
            model=TTS_MODEL,
            voice=TTS_VOICE,
            input=truncated,
            response_format="mp3",
        )
        # openai-python ≥1.0 returns a streaming-style response;
        # ``.read()`` collects the full bytes payload.
        audio_bytes = response.read()
        return base64.b64encode(audio_bytes).decode("utf-8")
    except Exception:
        # Silent failure — see docstring rationale.
        return ""


def transcribe(audio_bytes: bytes, filename: str, client: Optional[object]) -> str:
    """Run Whisper STT over an uploaded audio blob.

    Parameters
    ----------
    audio_bytes
        Raw audio payload (WebM/Opus from the browser MediaRecorder is the
        common case).
    filename
        Filename hint passed to the OpenAI SDK so it can infer the format.
    client
        OpenAI client instance, or ``None`` to short-circuit with an empty
        transcript.

    Returns
    -------
    str
        Transcribed text, or empty string on failure.
    """
    if client is None or not audio_bytes:
        return ""

    try:
        # The OpenAI SDK accepts a (filename, bytes, mimetype) tuple via
        # the "file" parameter for in-memory uploads.
        from io import BytesIO
        buf = BytesIO(audio_bytes)
        buf.name = filename  # SDK reads .name to infer extension
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=buf,
        )
        return (getattr(result, "text", "") or "").strip()
    except Exception:
        return ""
