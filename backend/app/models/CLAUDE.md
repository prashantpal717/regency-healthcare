# Backend Models — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/backend-standards.md`) for detailed SQLAlchemy ORM model shapes, enum definitions, foreign key index rules, and migration guidelines.

## Quick Invariants

1. **No PII:** Mask PII and use `patient_id` as references.
2. **Caregiver columns:** `Patient.user_id` must remain nullable.

Portability rules (portable column types, boolean server defaults, revision-id
length) load automatically from
[`.claude/rules/migrations-portability.md`](../../../.claude/rules/migrations-portability.md).

When requested to update documentation, update the migration list in [`backend/ARCHITECTURE.md §6`](../../ARCHITECTURE.md#6-models--migrations) and the data-model catalogue in [`docs/database_schema.md`](../../../docs/database_schema.md).
