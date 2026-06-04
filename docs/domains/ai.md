# Domain: AI

Three pluggable AI surfaces, all with deterministic offline fallbacks (no API key required to run).

| Surface | Code | Backing |
|---|---|---|
| Doctor-portal clinical AI (SOAP, brief, drug-interaction, discharge) | `app/ai/` (`client`, `anthropic_client`, `demo_client`, `prompts`, `symptom_router`) | Anthropic Claude + `DemoClient` fallback |
| Aria chatbot | `app/aria/` (`state`, `graph`, `nodes`, `retriever`, `prompts`, `tts`, `doctor_lookup`) · `aria_service.py` · router `aria.py` | LangGraph + OpenAI GPT-4o-mini + BM25 RAG |
| Patient health insights | `app/ai/health_insights/` · `health_insights_service.py` | LangGraph gather→score→summarise |
| Lab result interpretation | `lab_interpretation_graph.py` · `lab_summary.py` | LangGraph (HITL edit surface) |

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
