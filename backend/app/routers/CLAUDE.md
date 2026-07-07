# Backend Routers — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/backend-standards.md`) for detailed FastAPI router conventions, dependency-injection guides, status code maps, and canonical router shapes.

## Quick Invariants

1. **Transport only:** Routers must not contain business logic. They validate schema input, delegate to a service, and translate errors (`ValueError` → 400, `PermissionError` → 403, `LookupError` → 404).
2. **No PII:** Mask PII inside logging and responses.

Caregiver "acting-for" mechanics load automatically from
[`.claude/rules/caregiver-context.md`](../../../.claude/rules/caregiver-context.md).

When requested to update documentation, update [`backend/ARCHITECTURE.md`](../../ARCHITECTURE.md) §4 router table and [`docs/api_reference.md`](../../../docs/api_reference.md).
