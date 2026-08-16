# Saral Healthcare — Root Claude Code Context

<!-- Tier 0 of the context architecture (ADR 0008, 2026-07-07). Loads every
     session — keep under ~120 lines. Portal inventory lives in
     docs/portals.md, NOT here, so this file doesn't rot as portals ship. -->

This file is auto-loaded on every turn. Keep it small. Scope-specific
rules live in folder-level `CLAUDE.md` files (loaded when you work in
that folder) and path-scoped `.claude/rules/*.md` (loaded when you touch
matching files).

---

## What this is (Layer-0 identity)

Full-stack AI patient-experience + hospital platform for **Saral
Healthcare** (Kanpur · Lucknow · Gorakhpur). Monorepo of independently
deployable portals — patient, doctor, and a wide staff surface (pharmacy,
lab, blood bank, HR/ESS, inventory, IPD/nursing, billing, front desk,
voice command centre, …).

- **Portal inventory (live + planned): [`docs/portals.md`](./docs/portals.md)
  is the single source of truth.** Don't trust portal lists elsewhere.
- **Stack:** FastAPI + SQLAlchemy 2 async + Alembic + Pydantic 2 (backend) ·
  Next.js 16 App Router (Turbopack) + React 19 + TS + Tailwind + TanStack Query + Zustand (frontend) ·
  Postgres 16 / SQLite dev · Redis 7 · Meilisearch · Anthropic + OpenAI ·
  Pipecat + Sarvam voice sidecar (`voice/`).
- **Compliance:** DPDP Act 2023 + IT Act 2000. See `docs/compliance.md`.
- **Orientation in 60s:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) (index) →
  [`docs/README.md`](./docs/README.md) (docs index) → [`docs/domains/`](./docs/domains/).

---

## Hard rules (apply everywhere — no exceptions)

1. **Existing-feature safety.** Do not modify or remove code outside the
   scope of the current task. If a change touches more than the user
   asked for, flag it and stop.
2. **Never auto-save AI output.** Every LLM-generated mutation (SOAP
   notes, prescriptions, discharge summaries, AI insights persistence)
   must pass through a Human-in-the-Loop accept/reject gate.
3. **No secrets in code or comments.** No tokens, OTPs, JWT secrets,
   API keys, passwords, patient PII as examples.
4. **DPDP + IT Act compliance is non-negotiable.** Consent must be
   captured with timestamp + policy version. Mutations on patient data
   write to `audit_logs`. See [`docs/compliance.md`](./docs/compliance.md).
5. **Portable types only in ORM models.** Use `sa.Uuid`, `sa.JSON`,
   `sa.String`, `sa.Float`. Never import from `sqlalchemy.dialects.postgresql.*`
   — it breaks SQLite tests.
6. **i18n parity.** Every user-facing string ships in both
   `frontend/lib/i18n/en.ts` and `frontend/lib/i18n/hi.ts`.
7. **No skipping hooks.** `--no-verify` / `--no-gpg-sign` are never used
   unless the user explicitly asks.
8. **Plan changes that span subsystems.** If a task touches both
   `backend/` and `frontend/`, write the plan in the chat before
   editing — the per-subsystem `CLAUDE.md` files only auto-load when
   you're working inside them.
9. **Protected MVP demo profiles — never overwrite autonomously.**
   The mobile numbers `9140470194` (Prashant Shukla) and `7388714027`
   (Uma Chopra) belong to the MVP-presentation seed. Do not run
   `scripts/seed_patient_journey_demo.py` / `scripts/seed_mvp_presentation.py`
   or any patient-domain wipe, do not delete or re-bind the patient
   or user rows for these numbers, and do not run scripts that unset
   `PROTECT_DEMO_PROFILES` — **without an explicit ask from the user
   in the current session**. This applies to every subagent and every
   autonomous loop; a subagent's task description does not count as
   authorization. The runtime guard lives in
   [`backend/app/services/demo_profile_guard.py`](./backend/app/services/demo_profile_guard.py).

Concrete mechanics behind rules 2/4/5/6 auto-load from
[`.claude/rules/`](./.claude/rules/) (caregiver context · migrations
portability · i18n parity · HITL AI) when you touch matching files.

---

## Workflow rules

- **Development turn:** Do NOT proactively read, load, or edit documentation
  files (`ARCHITECTURE.md`, anything in `docs/`) to document edits on every
  turn. Document features inside PR / commit summaries. Update documentation
  only at the end when explicitly requested.
- **Documentation work** → use `/doc-feature <feature>` (writes to the right
  scoped doc, not a root file).
- **Coding standards** → the `document-fullstack-codebase` skill, vendored at
  [`.claude/skills/document-fullstack-codebase/`](./.claude/skills/document-fullstack-codebase/SKILL.md)
  (`references/{backend,frontend}-standards.md` + `production-code-quality.md`
  + `architecture-update.md`).

---

## Where to look (map of scoped context)

Full topic index: [`ARCHITECTURE.md`](./ARCHITECTURE.md) · docs index:
[`docs/README.md`](./docs/README.md) · per-domain ownership: [`docs/domains/`](./docs/domains/).

| Working in… | Auto-loaded context |
|---|---|
| `backend/**`                    | `backend/CLAUDE.md` (deep: `backend/ARCHITECTURE.md`) |
| `backend/app/{routers,services,models}/**` | that folder's `CLAUDE.md` |
| `backend/alembic/**`            | `.claude/rules/migrations-portability.md` |
| `frontend/**`                   | `frontend/CLAUDE.md` (deep: `frontend/ARCHITECTURE.md`) |
| `frontend/app/(public|portal|doctor|frontdesk|lab|blood-bank|employee|command-centre)/**` | that group's `CLAUDE.md` |
| `frontend/app/(admin)/**`       | `(admin)/CLAUDE.md` (+ `hr/` and `inventory/` have their own) |
| `voice/**`                      | `voice/CLAUDE.md` (Aria-Voice sidecar) |

### Top-level reference docs (read ONLY on demand, not on every turn)

- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — 1-page system index
- [`docs/README.md`](./docs/README.md) — index into the modular `docs/` set
- [`docs/portals.md`](./docs/portals.md) — portal status + paths (SSOT)
- [`docs/compliance.md`](./docs/compliance.md) — DPDP / audit / consent / RBAC
- [`README.md`](./README.md) — quick-start, demo credentials

---

## Slash commands (workflow accelerators in `.claude/commands/`)

| Command | Use when |
|---|---|
| `/add-endpoint <domain>`      | Adding a backend route — scaffolds router + service + schema + tests |
| `/add-portal-page <portal> <name>` | Adding a frontend page — scaffolds with conventions |
| `/new-portal <name>`          | Bootstrapping a whole new portal folder |
| `/doc-feature <feature>`      | Updating docs after a feature lands |
| `/audit-portal <portal>`      | Verifying a portal follows its own CLAUDE.md |

---

## Never do

- Skip the per-folder `CLAUDE.md` / path rules and rely on root context alone.
- Inline cross-cutting docs into a feature's `CLAUDE.md` (link to the deep doc instead).
- Add a TODO without an owner: `TODO(prashant): reason` not bare `TODO`.
- Write to root `ARCHITECTURE.md` for a feature change — write to the scoped
  `backend/ARCHITECTURE.md` or `frontend/ARCHITECTURE.md`.
