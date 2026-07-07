---
paths:
  - "backend/alembic/versions/**"
  - "backend/app/models/**"
---

<!-- Owner: prashant · Added 2026-07-07 (ADR 0008). This rule exists because
     nothing else loads when editing alembic/versions/ — the gotchas below have
     each caused a real Postgres-only failure that SQLite tests cannot catch. -->

# Migrations & ORM portability (Postgres prod / SQLite tests)

Production is PostgreSQL 16, but the pytest suite builds its schema with
`create_all` and **never executes migration files** (conftest.py), and
SQLite/dev configs don't enforce what Postgres does. Migration bugs therefore
surface only on a real Postgres deploy — test there (`docker run postgres:16`,
port 5433) before shipping a migration.

- **Portable column types only:** `sa.Uuid(as_uuid=True, native_uuid=True)`,
  `sa.JSON`, `sa.String`, `sa.Float`. Never import from
  `sqlalchemy.dialects.postgresql.*` (root hard rule; ADR 0002).
- **Boolean server defaults:** `sa.text("true")` / `sa.text("false")` — never
  `sa.text("1")` / `sa.text("0")`. Verified failure mode (fixed 2026-07-07):
  migrations 0001/0002 used integer defaults on 11 boolean columns and broke
  fresh Postgres deploys with `DatatypeMismatchError` at 0001.
- **Revision ids:** `alembic/env.py` pre-widens `alembic_version.version_num`
  to `varchar(255)` (`_ensure_wide_version_table`) because ids over Alembic's
  32-char default (e.g. `0075_…_preauth_fields`, 35 chars) used to kill fresh
  Postgres upgrades. Don't remove that shim; still prefer short
  `NNNN_verb_noun` ids.
- **Enums:** stored as VARCHAR (`native_enum=False`) — see `app/models/user.py`.
