"""Aria — LangGraph + OpenAI vectorless RAG chatbot for Regency Healthcare.

Package layout
--------------
``state.py``      Shared :class:`AriaConversationState` TypedDict.
``retriever.py``  Vectorless BM25 retriever over ``regency_knowledge.md``.
``prompts.py``    System prompt, intent prompt, consent / scope templates.
``nodes.py``      Pure-function LangGraph nodes (no FastAPI / HTTP coupling).
``graph.py``      ``StateGraph`` wiring + compiled-graph singleton.
``tts.py``        OpenAI TTS-1 wrapper that emits base64 MP3.

Design contract
---------------
* **Token-bound** — every LLM call must stay under 800 tokens total.
* **Zero-LLM paths** — emergency / consent / scope guard / greeting must
  return from template lookups; they never hit OpenAI.
* **DPDP-first** — no PII flows into the graph until ``consent_given`` is
  ``True``. The consent node short-circuits before any retrieval.
* **Stateless across requests** — session continuity is reconstructed
  from the ``conversation_history`` field sent with each request.
"""
