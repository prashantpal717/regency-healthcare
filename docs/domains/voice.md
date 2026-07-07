# Domain: Voice telephony (Aria-Voice + Command Centre)

Inbound phone agent (Exotel → Pipecat → Sarvam STT/LLM/TTS) with a staff
dashboard. **Aria-Voice ≠ Aria-Chat** — the web/WhatsApp chatbot is
OpenAI-backed (`app/aria/`); caller speech is Sarvam-only (DPDP
sovereignty).

| Layer | Owns |
|---|---|
| Sidecar | `voice/` (`server.py` WS `/ws/exotel` · `bot.py` pipeline · `knowledge.py` · `portal_client.py`), port **8001** |
| Router | `voice.py` (`/api/voice/*` ingest + reads + SSE live stream) |
| Services | `voice_service` · `voice_analytics_service` · job `voice_analytics_drain` |
| Models | `models/voice_call.py` (calls / turns / analytics / agent health) |
| Frontend | `frontend/app/(command-centre)/**` (see its `CLAUDE.md`) · components `components/voice/*` |
| Migration | `0063` |

**Key contracts**
- Reporting is best-effort with a shared secret (`VOICE_INGEST_SECRET`) —
  calls must survive the portal being down.
- Knowledge base single-source: `backend/knowledge_base/regency_knowledge.md`.

**Deep docs:** [`voice/README.md`](../../voice/README.md) ·
[`voice/CLAUDE.md`](../../voice/CLAUDE.md) ·
[`backend/ARCHITECTURE.md §16`](../../backend/ARCHITECTURE.md).
