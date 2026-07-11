---
paths:
  - "backend/app/ai/**"
  - "backend/app/aria/**"
  - "backend/app/analytics/**"
  - "voice/**"
  - "frontend/components/aria/**"
  - "frontend/components/doctor/ai/**"
---

<!-- Owner: prashant · Added 2026-07-07 (ADR 0008). Concrete mechanics behind
     the root "never auto-save AI output" hard rule. -->

# AI mutations — HITL gate + pluggable clients

- **No LLM-generated mutation auto-saves** (root hard rule; ADR 0003). Doctor
  portal: stream into `<AIOutputReview>` accept/reject. Inventory forecasts:
  Accept raises a *draft* requisition. Lab interpretation: pathologist edit
  surface before release. HR (resume parse, attrition, payroll anomalies):
  acknowledge/dismiss.
- **Pluggable clients:** route Anthropic via `app.ai.get_llm_client()`; OpenAI
  via LangGraph graph builders. Every path must keep its deterministic offline
  stub fallback working (no API key = demo mode still runs).
- **OpenAI params are model-specific** — use `app/ai/openai_params.py`, don't
  hand-roll (wrong params fail silently, e.g. `max_tokens` vs
  `max_completion_tokens`).
- **Voice provider split (owner decision 2026-07-05):** caller *audio* is
  Sarvam-only (STT/TTS, India-hosted); the voice *brain* is OpenAI
  (gpt-4o-mini via `VOICE_LLM_PROVIDER`), consistent with Aria-Chat
  web/WhatsApp using OpenAI for caller text (see `voice/bot.py` docstring).
