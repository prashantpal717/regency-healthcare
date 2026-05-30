# Backend Services — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/backend-standards.md`) for detailed business logic patterns, domain error contracts, database transaction bounds, and LLM Graph integrations.

## Quick Invariants

1. **Vendor-agnostic:** Do not import FastAPI elements (`HTTPException`, `Request`, `Response`) inside services.
2. **Domain Exceptions:** Raise standard Python exceptions (`ValueError`, `PermissionError`, `LookupError`), letting the router handle HTTP mapping.
3. **Pluggable AI:** Route LLM calls through `app.ai.get_llm_client()` (for Anthropic) or graph builders (for OpenAI) to preserve offline demo capabilities.
4. **Caregiver logging:** Audit mutations on dependents via `caregiver_service.write_audit()`. Log UUIDs only, never PII.
