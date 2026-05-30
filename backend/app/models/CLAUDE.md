# Backend Models — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/backend-standards.md`) for detailed SQLAlchemy ORM model shapes, enum definitions, foreign key index rules, and migration guidelines.

## Quick Invariants

1. **Portable types only:** Use `sa.Uuid(as_uuid=True, native_uuid=True)`, `sa.JSON`, `sa.String`, `sa.Float` — never Postgres-specific dialects (breaks SQLite tests).
2. **Boolean defaults in migrations:** Use `sa.text("true")` / `sa.text("false")`, never `"1"`/`"0"`.
3. **No PII:** Mask PII and use `patient_id` as references.
4. **Caregiver columns:** `Patient.user_id` must remain nullable.

When requested to update documentation, update the migration list in [`backend/ARCHITECTURE.md §6`](../../ARCHITECTURE.md#6-models--migrations) and the data-model catalogue in [`docs/database_schema.md`](../../../docs/database_schema.md).
