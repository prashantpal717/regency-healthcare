# ADR-0002: Portable ORM types only

- **Status:** Accepted
- **Date:** 2026-06-04 (back-filled)

## Context
Production runs PostgreSQL 16; tests and quick local dev run SQLite. The
test suite must execute without a Postgres container.

## Decision
ORM models use only portable SQLAlchemy types (`sa.Uuid`, `sa.JSON`,
`sa.String`, `sa.Float`, `sa.Integer`). No imports from
`sqlalchemy.dialects.postgresql.*`. Migrations use `render_as_batch=True`
and `sa.text("true")`/`sa.text("false")` for boolean defaults.

## Consequences
- SQLite test DB stays valid; Postgres-only types can't sneak in.
- Some Postgres features (native arrays, JSONB operators) are unavailable
  by choice. Enforced by: root `CLAUDE.md` rule 5,
  `backend/app/models/CLAUDE.md`, `backend/ARCHITECTURE.md §6`.
