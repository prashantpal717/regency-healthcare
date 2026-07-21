# Aria-Voice Sidecar — Claude Code Context

<!-- Added 2026-07-07 (ADR 0008) — this directory previously had no scoped
     context. File-by-file map + integration diagram live in ./README.md;
     don't duplicate them here. -->

Pipecat telephony agent: Exotel inbound calls → `server.py` WebSocket
(`/ws/exotel`) → Sarvam STT/LLM/TTS (Hindi/Hinglish). **Aria-Voice ≠
Aria-Chat** — the web chatbot is `backend/app/aria/` (OpenAI-backed); they
only share the persona.

## Workflow Commands

The sidecar and its Exotel-facing ngrok tunnel run on the **host** (not
Docker) — the Pipecat/audio image was ~2.3 GB. Other services (backend,
frontend, postgres, redis, meili, whatsapp ngrok) stay in Docker.

| Task | Command |
|---|---|
| Show run instructions | `make voice` (repo root) |
| Run the sidecar from host venv | `make voice-local` → uvicorn on **:8001** |
| Open the Exotel ngrok tunnel | `make voice-tunnel` → reserved `NGROK_VOICE_DOMAIN` |
| Ports | backend :8000 · frontend :3000 · **sidecar :8001 (host)** |

Run `voice-local` and `voice-tunnel` in two terminals. `PORTAL_BASE_URL` in
`voice/.env` already points at `http://127.0.0.1:8000` for the dockerized
backend published on the host.

## Local Invariants

1. **Provider split (owner decision 2026-07-05):** caller **audio** stays
   Sarvam-only (STT saaras:v3 + TTS bulbul:v3, India-hosted); the reasoning
   **brain is OpenAI** (`VOICE_LLM_PROVIDER=openai`, default gpt-4o-mini) —
   same provider as Aria-Chat web/WhatsApp. `VOICE_LLM_PROVIDER=sarvam`
   reverts. Grounding calls the portal's `POST /api/aria/booking/search`.
2. **Knowledge base is single-source:** `knowledge.py` reads
   `../backend/knowledge_base/regency_knowledge.md` — never copy it here.
3. **Reporting is best-effort:** call flow must survive the portal being
   down; ingest goes to `/api/voice/*` with the `VOICE_INGEST_SECRET`
   shared secret, off the latency-critical path.
4. **Secrets** (`SARVAM_API_KEY`, `VOICE_INGEST_SECRET`) live in
   `voice/.env` — never in code or docs.

Deep reference: [`voice/README.md`](./README.md) ·
[`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §16 ·
dashboard [`frontend/app/(command-centre)/CLAUDE.md`](../frontend/app/(command-centre)/CLAUDE.md).
