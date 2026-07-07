# 0008 — Tiered documentation / context architecture

**Status:** Accepted (2026-07-07)

## Context

The repo had a lean root `CLAUDE.md` but: stale portal claims (Employee/
Inventory/Blood Bank/IPD/Analytics listed "planned" while live), three
route groups + the voice sidecar with no scoped context, the inventory
page table duplicated in two files, no `.claude/rules/` (nothing loaded
for `alembic/versions/` work), a contradiction between the
`document-fullstack-codebase` skill (always update docs) and the root
workflow rule (only when requested), and a flat un-indexed `docs/`.

## Decision

Four loading tiers, placed by *when context loads*, not by topic:

- **Tier 0** — root `CLAUDE.md` (≤120 lines): identity, hard rules,
  pointer map. Portal inventory delegated to `docs/portals.md` (SSOT).
- **Tier 1a** — per-directory `CLAUDE.md`, lazy-loaded. Added
  `(admin)/hr/`, `(command-centre)/`, `voice/`; slimmed `(admin)/`.
- **Tier 1b** — `.claude/rules/*.md`, all with `paths:` frontmatter
  (zero cold-start cost): caregiver-context · migrations-portability ·
  i18n-parity · hitl-ai. Single source for cross-cutting mechanics.
- **Tier 2** — skill (shortened description; Step 6 aligned with
  docs-only-when-requested; report template moved to a reference file)
  and slash commands (portal enumerations fixed).
- **Tier 3** — `docs/` indexed by `docs/README.md`; runbooks → 
  `docs/runbooks/`, superseded blueprints → `docs/archive/`;
  `CODE_DOCUMENTATION_REPORT.md` reduced to a legacy pointer.

**Deviation from the approved plan, forced by disk reality:** portal
design docs stay flat at `docs/` (no `designs/` folder) because
application-code comments (models, migrations, components,
`analytics/__init__.py`) cite their paths and code is read-only to doc
refactors. Only zero-code-ref files moved. Additionally, three stale
`docs/portals.md` rows (IPD, Analytics, OT) were corrected against disk.

## Consequences

- Cold start stays ~1.5k tokens; portal work loads only relevant context;
  migration edits now load the Postgres/SQLite gotchas.
- Moving a design doc in future requires a code-comment sweep first.
- `docs/api_reference.md` + `database_schema.md` were last verified
  2026-06-26 — flagged in `docs/README.md`, re-verification owed.
- Follow-up (out of scope here): a Stop-hook that proposes CLAUDE.md
  updates per session. (Two migration fixes landed the same day in
  separate tasks: the `alembic_version` varchar(32) shim in
  `backend/alembic/env.py`, and boolean server defaults in migrations
  0001/0002 — fresh Postgres now migrates cleanly to head.)
