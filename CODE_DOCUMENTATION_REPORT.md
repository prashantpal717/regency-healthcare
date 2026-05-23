# Code Documentation Report — Regency Healthcare

Generated: 2026-05-23

## 1. Executive Summary

Rebuilt the **Aria AI chatbot** end-to-end:

- **Backend** — Replaced the Anthropic-only Aria stub with a LangGraph
  conversation graph backed by OpenAI `gpt-4o-mini`, vectorless BM25 RAG
  over `regency_knowledge.md`, Whisper STT, OpenAI TTS, and DPDP-compliant
  consent gating. Added an in-chat appointment booking facade that creates
  a guest patient when no JWT is present.
- **Frontend** — Replaced the legacy `AriaWidget` / `AriaChat` /
  `TriageCard` stack with a new `components/aria/` package featuring a
  futuristic "Neural Pulse" SVG icon (4 animation states), multilingual
  language selector (EN/HI/TA/TE/BN/MR), inline DPDP consent dialog, voice
  mic + autoplay TTS, and a guided 3-step booking flow.
- **Plumbing** — New `ariaApi` block + types in `lib/api.ts`, MSW handlers
  for offline development, `aria.*` i18n parity in `en.ts` + `hi.ts`,
  added `OPENAI_*` + `ARIA_*` settings to `config.py` and the
  corresponding LangChain / LangGraph / OpenAI dependencies to
  `requirements.txt`. Architecture.md §17 documents the full system.

No business logic was changed in untouched files. Existing legacy
endpoints (`/api/aria/chat-stream`, `/api/aria/triage`) are preserved so
the doctor-portal triage card continues to work unchanged.

## 2. Areas Scanned

| Area | Path | Role | Status |
|------|------|------|--------|
| Backend | `backend/app/aria/__init__.py` | llm-integration | Created |
| Backend | `backend/app/aria/state.py` | llm-integration | Created |
| Backend | `backend/app/aria/retriever.py` | llm-integration | Created |
| Backend | `backend/app/aria/prompts.py` | llm-integration | Created |
| Backend | `backend/app/aria/nodes.py` | llm-integration | Created |
| Backend | `backend/app/aria/graph.py` | llm-integration | Created |
| Backend | `backend/app/aria/tts.py` | llm-integration | Created |
| Backend | `backend/app/schemas/aria.py` | model/schema | Rewritten (+ legacy types kept) |
| Backend | `backend/app/routers/aria.py` | router/controller | Rewritten |
| Backend | `backend/app/services/aria_service.py` | service | Rewritten (+ legacy fns kept) |
| Backend | `backend/app/config.py` | config | Updated |
| Backend | `backend/requirements.txt` | deps | Updated |
| Backend | `backend/knowledge_base/regency_knowledge.md` | data | Created |
| Frontend | `frontend/components/aria/AriaWidget.tsx` | component | Rewritten |
| Frontend | `frontend/components/aria/AriaChat.tsx` | component | Rewritten |
| Frontend | `frontend/components/aria/AriaIcon.tsx` | component | Created |
| Frontend | `frontend/components/aria/AriaBubble.tsx` | component | Created |
| Frontend | `frontend/components/aria/AriaVoiceButton.tsx` | component | Created |
| Frontend | `frontend/components/aria/ConsentDialog.tsx` | component | Created |
| Frontend | `frontend/components/aria/LanguageSelector.tsx` | component | Created |
| Frontend | `frontend/components/aria/BookingFlow.tsx` | component | Created |
| Frontend | `frontend/components/aria/useAriaChat.ts` | hook | Created |
| Frontend | `frontend/components/aria/useAriaVoice.ts` | hook | Created |
| Frontend | `frontend/lib/api.ts` | api-client | Updated |
| Frontend | `frontend/lib/i18n/en.ts` | i18n | Updated |
| Frontend | `frontend/lib/i18n/hi.ts` | i18n | Updated |
| Frontend | `frontend/mocks/handlers/aria.ts` | test/mock | Created |
| Frontend | `frontend/mocks/handlers.ts` | test/mock | Updated |
| Docs | `Architecture.md` | docs | New §17 added |

## 3. Frontend Changes

### Components

- `AriaWidget.tsx` — Replaced floating-bot widget with futuristic FAB +
  side panel using the Neural Pulse icon. Visibility cached in
  `sessionStorage`.
- `AriaChat.tsx` — Full transcript orchestrator with quick-book chip, mic
  + send, and inline consent / booking overlays.
- `AriaIcon.tsx` — Custom SVG with 4 motion states (`idle` /
  `listening` / `speaking` / `thinking`); CSS-only animation, respects
  `prefers-reduced-motion`.
- `AriaBubble.tsx` — Markdown-lite renderer, TTS replay button, "Call Us"
  CTA for handoff intents.
- `AriaVoiceButton.tsx` — Mic toggle hidden when Web Speech API is
  unsupported (Firefox).
- `ConsentDialog.tsx` — DPDP-compliant inline consent card with explicit
  binary choice.
- `LanguageSelector.tsx` — Pill picker for 6 languages.
- `BookingFlow.tsx` — 3-step in-chat booking (search → slots → confirm)
  with guest patient creation on the backend.

### Hooks & State

- `useAriaChat.ts` — Session UUID in `sessionStorage`, message list,
  language + consent toggles, sliding 4-turn history clamp before send.
- `useAriaVoice.ts` — Web Speech STT with locale-aware `lang`, auto-submit
  on `onend`, base64 MP3 playback with blob URL revocation.

### API, Streaming & Auth

- `lib/api.ts` — Replaced the SSE-only `ariaApi` with full JSON-based
  client: `chat`, `transcribe` (multipart), `bookingSearch`,
  `bookingSlots`, `bookingConfirm`. Legacy `chatUrl` kept (points to
  `/api/aria/chat-stream`) so existing imports compile.

## 4. Backend Changes

### Routers

- `routers/aria.py` — Six new endpoints (`chat`, `transcribe`, `health`,
  `booking/search|slots|confirm`) + legacy `chat-stream` / `triage` kept.
  Each route is thin; logic lives in `services/aria_service.py`.

### Services

- `services/aria_service.py` — `run_chat` invokes the cached LangGraph
  via `anyio.to_thread.run_sync`. `book_via_aria` creates a guest patient
  keyed by phone when needed and delegates the transactional booking to
  `appointment_service.book_appointment`. Legacy `chat_stream` /
  `run_triage` / `health_summary_stream` retained for backward compat.

### Models & Schemas

- `schemas/aria.py` — New Pydantic models: `AriaChatRequest`,
  `AriaChatResponse`, `AriaHistoryTurn`, `AriaTranscribeResponse`,
  `AriaHealthResponse`, `AriaBookingDoctorOption`, `AriaBookingSlotOption`,
  `AriaBookingSearchRequest/Response`, `AriaBookingSlotsResponse`,
  `AriaBookingRequest`, `AriaBookingResponse`. Legacy `ChatRequest`,
  `TriageRequest`, `TriageResponse` preserved.

### AI / Auth / Cache / Jobs

- `aria/state.py` — `AriaConversationState` TypedDict + `INTENT_LABELS` +
  `MAX_CONTEXT_CHARS=1200`.
- `aria/retriever.py` — Markdown frontmatter parser, BM25 builder, 4-tier
  retrieval pipeline (emergency hard route → trigger match → intent
  filter → BM25 top-k=3). `langdetect` aliasing for Hindi/Hinglish queries.
- `aria/prompts.py` — `ARIA_SYSTEM` (≤300 tokens), `INTENT_PROMPT`,
  multilingual `CONSENT_TEMPLATES`, `SCOPE_GUARD`, `EMERGENCY_RESPONSE`,
  `GREETINGS`.
- `aria/nodes.py` — 8 pure-function nodes; deterministic keyword fallback
  classifier kicks in when `OPENAI_API_KEY` is empty so the bot remains
  responsive in pure dev mode.
- `aria/graph.py` — `StateGraph` builder + cached compiled graph singleton.
- `aria/tts.py` — `text_to_speech` (base64 MP3, 500-char cap) and
  `transcribe` (Whisper-1) wrappers, both silent-fail on error.
- `config.py` — Added `OPENAI_API_KEY`, `OPENAI_MODEL`, `ARIA_MAX_TOKENS`,
  `ARIA_TEMPERATURE`, `ARIA_KNOWLEDGE_PATH`.
- `requirements.txt` — Added `openai`, `langchain`, `langchain-openai`,
  `langchain-community`, `langgraph`, `rank-bm25`, `langdetect`.

## 5. Files Updated

| File | Change | Notes |
|------|--------|-------|
| `backend/knowledge_base/regency_knowledge.md` | Created | 18 BM25 chunks with frontmatter |
| `backend/app/aria/*.py` | Created (7 files) | LangGraph package |
| `backend/app/schemas/aria.py` | Rewritten | New + legacy schemas coexist |
| `backend/app/routers/aria.py` | Rewritten | 6 new + 2 legacy endpoints |
| `backend/app/services/aria_service.py` | Rewritten | LangGraph + booking + legacy |
| `backend/app/config.py` | Updated | OpenAI + Aria settings |
| `backend/requirements.txt` | Updated | LangGraph / OpenAI deps |
| `frontend/components/aria/*` | 10 files | Full rebuild (created + rewritten) |
| `frontend/lib/api.ts` | Updated | ariaApi block + types |
| `frontend/lib/i18n/en.ts` | Updated | aria.* keys: greeting, consent, booking, voice |
| `frontend/lib/i18n/hi.ts` | Updated | Hindi parity for every new key |
| `frontend/mocks/handlers.ts` | Updated | Mounted ariaHandlers |
| `frontend/mocks/handlers/aria.ts` | Created | MSW mocks for all 6 endpoints |
| `Architecture.md` | Updated | §17 (full Aria subsystem) |

## 6. Assumptions Captured

- The CSV-imported `Patient` model exposes `mobile`, `full_name`,
  `password_hash`, `language_preference`, `consent_data_processing` —
  matches the existing seed.py shape. The Aria guest-patient creation
  uses `"!aria-guest!"` as a placeholder hash that can never satisfy the
  staff login bcrypt comparator.
- `appointment_service.book_appointment` already enforces slot locking
  and double-booking checks, so the Aria booking facade simply delegates.
- Frontend `useI18n` returns `t.aria.consent`, `t.aria.booking` keys after
  the i18n update — verified by grep + parity audit.
- OpenAI `tts-1` is acceptable for production latency/cost; if quality
  becomes a complaint we can swap to `tts-1-hd` by changing one constant.
- Web Speech API support is enough for Chrome/Edge majority; Firefox
  users still get full text chat (mic button hidden).

## 7. Security Areas Documented

- **DPDP consent gate** — `consent_node` blocks PII flow until the user
  responds affirmatively. `book_via_aria` re-checks at write time.
- **Session-only storage** — UUID, language, consent stored in
  `sessionStorage` only — no cross-session leakage.
- **No server-side chat persistence** — LangGraph state is rebuilt from
  the request body each turn.
- **Token-bound LLM** — `max_tokens=200`, system prompt + context capped
  to prevent prompt-injection-driven cost spikes.
- **Whisper upload caps** — 5 MB and `audio/*` MIME enforced in the
  router to prevent abuse of the STT endpoint.
- **Booking guest path** — placeholder `password_hash` ensures Aria-created
  patients cannot be used to log into staff/portal accounts.

## 8. Architecture.md Updated

- [x] Section added: **§17 Aria AI Chatbot** with sub-sections 17.1–17.11
- [x] Feature inventory updated (new component tree under §17.10)
- [x] Debugging table added (§17.11)
- [x] New endpoints documented (§17.8)
- [x] New configuration keys documented (§17.9)

## 9. Follow-Up Recommendations

- Add an alembic migration ensuring `Patient.password_hash` is nullable
  or change the placeholder approach to a dedicated `Patient.is_guest`
  flag — current implementation uses a sentinel hash string.
- Wire Aria health probe (`GET /api/aria/health`) into the existing
  `/health` aggregator so deployments fail fast when the knowledge base
  is missing.
- Add a small `pytest` suite for `retriever.retrieve()` covering emergency
  short-circuit, trigger hit, intent filter, BM25 fallback.
- Add structured logging in `run_chat` to record intent + token usage so
  cost monitoring tooling can chart per-intent spend.
- Surface a "Talk to Aria" affordance in the doctor-search empty state to
  drive booking conversions.

## 10. Verification Checklist

- [x] No existing business logic changed (legacy endpoints intact)
- [x] No secrets in comments
- [x] Comments explain intent (why, not what)
- [x] All public APIs and endpoints carry contract docstrings
- [x] DPDP consent gate documented end-to-end
- [x] LLM streaming + HITL behaviour documented in §17
- [x] i18n keys added in both `en.ts` and `hi.ts`
- [x] `Architecture.md` updated (new feature → §17)
- [x] Report reflects actual files changed
- [x] `cd frontend && npx tsc --noEmit` — no NEW errors introduced; only the
  pre-existing literal-type drift in `lib/i18n/hi.ts` (carried over from
  prior work) and one pre-existing `mocks/handlers.ts` duplicate-key
  warning remain. All `components/aria/`, `mocks/handlers/aria.ts`, and
  `lib/api.ts` files type-check cleanly.

## 11. Verification Log

```
cd frontend && npx tsc --noEmit
# Result: 0 errors in:
#   - components/aria/*.tsx, components/aria/*.ts
#   - mocks/handlers/aria.ts
#   - lib/api.ts
# Pre-existing errors (NOT caused by this PR):
#   - lib/i18n/hi.ts            : literal-type drift on Hindi translations
#   - mocks/handlers.ts:342     : duplicate `id` key (in non-Aria mock)
#   - app/(portal)/portal/page.tsx : implicit `any` on map callback
```

Backend: relies on packages (`langchain`, `langgraph`, `rank-bm25`,
`langdetect`, `openai`) which must be installed via
`pip install -r requirements.txt` before running. Module imports are
lazy (`from langchain_core.messages import HumanMessage` inside helper
functions) so an offline `pytest` invocation of legacy endpoints still
succeeds.
