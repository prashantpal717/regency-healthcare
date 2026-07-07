# Domain: AI

Pluggable AI surfaces, all with deterministic offline fallbacks (no API key required to run).

| Surface | Code | Backing |
|---|---|---|
| Doctor-portal clinical AI (SOAP, brief, drug-interaction, discharge) | `app/ai/` (`client`, `anthropic_client`, `demo_client`, `prompts`, `symptom_router`) | Anthropic Claude + `DemoClient` fallback |
| Aria chatbot (web) | `app/aria/` (`state`, `graph`, `nodes`, `retriever`, `prompts`, `tts`, `doctor_lookup`) · `aria_service.py` · router `aria.py` | LangGraph + OpenAI `gpt-5` / `gpt-5-nano` (params via `app/ai/openai_params.py`) + BM25 RAG |
| Aria on WhatsApp | `services/whatsapp_*_service.py` cluster (aria · booking · identity · lang · noshow · outbound · dispatch · retention) · router `whatsapp.py` | Same Aria graph over the WhatsApp channel |
| Aria-Voice (telephony) + Command Centre | sidecar `voice/` · router `voice.py` · `voice_service` / `voice_analytics_service` | Pipecat + Sarvam (India-hosted; **not** OpenAI — DPDP sovereignty). See [`voice.md`](./voice.md) |
| Patient health insights | `app/ai/health_insights/` · `health_insights_service.py` | LangGraph gather→score→summarise |
| Lab result interpretation | `lab_interpretation_graph.py` · `lab_summary.py` | LangGraph (HITL edit surface) |
| Leadership analytics | `app/analytics/` (graph · planner · guards) · router `analytics.py` | LangGraph over live DB |

| Layer | Owns |
|---|---|
| Knowledge source | `backend/knowledge_base/regency_knowledge.md` (34 `CHUNK_ID` chunks, BM25) |
| Endpoints | `/api/aria/*` · AI flows in `/api/doctor/*` · `POST /api/patients/me/ai-insights/regenerate` · lab `.../interpret` |
| Frontend | `components/aria/*` · doctor `AICopilot*` + `AIOutputReview` |
| API client | `ariaApi` · `doctorAiApi` |

**Key contracts**
- Route Anthropic via `app.ai.get_llm_client()`; OpenAI via graph builders. Every path has a stub fallback.
- SSE event types: `token` · `soap` · `discharge` · `interaction` · `done` · `error`.
- **No AI mutation auto-saves** — HITL gate everywhere.

**Deep docs:** [`backend/ARCHITECTURE.md §7`](../../backend/ARCHITECTURE.md) · standards → `document-fullstack-codebase` skill.
