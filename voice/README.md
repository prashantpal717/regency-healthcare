# Aria-Voice — telephony voice agent (sidecar)

The inbound voice support agent for Regency Healthcare, now part of the
monorepo. Callers dial in via **Exotel**; **Pipecat** orchestrates the audio
loop; **Sarvam AI** does STT, LLM, and TTS (Hindi/Hinglish, India-hosted). It
grounds answers in the portal's knowledge base and live doctor data, and
reports every call to the portal's Command Centre.

> **Naming:** this phone agent is **Aria-Voice**. The portal's web chatbot
> (`backend/app/aria/`, OpenAI-backed) is **Aria-Chat**. They are different
> systems that happen to share the spoken "Aria" persona.

> **Sovereignty (DPDP Act 2023):** the voice path is **Sarvam-only**. The
> OpenAI-backed Aria-Chat pipeline is never used for caller speech — only the
> portal's plain-DB `POST /api/aria/booking/search` endpoint is called for
> live doctor availability.

## Files

| File | Role |
|---|---|
| `server.py`        | FastAPI WebSocket entrypoint (`/ws/exotel`) + health heartbeat. |
| `bot.py`           | The Pipecat pipeline (Sarvam STT→LLM→TTS) + transcript reporting. |
| `knowledge.py`     | Local KB retrieval + live doctor search grounding. |
| `portal_client.py` | Fire-and-forget reporter to the portal's `/api/voice/*` ingest API. |

The knowledge base is **not** duplicated here — `knowledge.py` reads the
portal's single-source `../backend/knowledge_base/regency_knowledge.md`.

## How it integrates with the portal

```
Caller → Exotel → tunnel → server.py (:8001) → Pipecat/Sarvam → caller
                                   │
                                   └── HTTP (shared secret) ──▶ portal /api/voice/{calls,health}
                                          start · turn · end · heartbeat
                                                     │
                                                     ▼
                                   voice_calls / _turns / _analytics / _agent_health
                                                     │
                                                     ▼  SSE + reads
                                            Command Centre dashboard
```

Reporting is **best-effort**: if the portal is down, the call continues
normally and the data is simply not logged. Nothing here is on the
latency-critical path.

## Run locally

The portal owns ports **8000** (backend) and **3000** (frontend), so the
sidecar runs on **8001**.

```bash
cd voice
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in SARVAM_API_KEY + VOICE_INGEST_SECRET
uvicorn server:app --host 0.0.0.0 --port 8001
```

`VOICE_INGEST_SECRET` **must match** the portal's `.env` value, or the portal
rejects call logging with 401.

## Expose to Exotel — free, local only (no paid infra)

Exotel needs a public `wss://` URL. Use a **free** tunnel:

```bash
# Recommended: Cloudflare Tunnel — free, more stable hostname, pick a nearby region.
cloudflared tunnel --url http://localhost:8001

# Alternative: ngrok free tier — note the URL CHANGES on every restart, so the
# Exotel App Bazaar config must be updated each time (a known demo risk).
ngrok http 8001
```

Put the resulting `wss://<tunnel-host>/ws/exotel` URL in the Exotel App Bazaar
Voicebot applet. Optionally set `PUBLIC_TUNNEL_URL` in `.env` so the Command
Centre's health panel shows where Exotel is pointed.

## Known status (from the standalone repo's `memory.md`)

- ✅ Exotel↔Pipecat↔Sarvam loop confirmed on real live calls.
- 🔶 **Latency:** Sarvam LLM time-to-first-token ~3.9s dominates the ~4–5s/turn
  (target <1.2s). `reasoning_effort="low"` is set; verify on a live call.
- 🔶 **Restart-cascade:** a caller talking over a slow reply can restart
  generation mid-call — a design fix is tracked for a later phase.
- ❌ Human-transfer (Exotel Passthru) is **out of scope** this phase; escalation
  is flag + callback.
