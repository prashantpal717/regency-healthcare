# Regency Healthcare — Root Claude Code Context

This file is auto-loaded on every turn. Keep it small. Scope-specific
rules live in the folder-level `CLAUDE.md` files Claude Code loads as
you navigate into them.

---

## What this is (Layer-0 identity)

Full-stack AI patient-experience + hospital platform for **Regency
Healthcare** (Kanpur · Lucknow · Gorakhpur). Monorepo of independently
deployable portals.

- **Stack:** FastAPI + SQLAlchemy 2 async + Alembic + Pydantic 2 (backend) ·
  Next.js 14 App Router + TS + Tailwind + TanStack Query + Zustand (frontend) ·
  Postgres 16 / SQLite dev · Redis 7 · Meilisearch · Anthropic + OpenAI.
- **Live portals:** Public · Patient (+ caregiver) · Doctor · Pharmacy ·
  Operations/Admin · Front Desk · Billing & Finance · Lab & Pathology.
  Planned: Employee · Inventory · Super-admin (see `docs/portals.md`).
- **Compliance:** DPDP Act 2023 + IT Act 2000. See `docs/compliance.md`.
- **Orientation in 60s:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) (index) →
  domain map in [`docs/portals.md`](./docs/portals.md).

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

---

## Workflow rules

- **Development turn:** Do NOT proactively read, load, or edit documentation files (like `CODE_DOCUMENTATION_REPORT.md`, `ARCHITECTURE.md`, or anything in the `docs/` folder) to document edits on every turn. Document features inside PR / commit summaries. Update documentation only at the end when explicitly requested.
- **Documentation work** → use `/doc-feature <feature>` slash command (writes to the right scoped doc, not a root file).
- **Coding standards** → the `document-fullstack-codebase` skill, vendored in-repo at [`.claude/skills/document-fullstack-codebase/`](./.claude/skills/document-fullstack-codebase/SKILL.md) (so it loads in Claude Code sandbox/web sessions, not just the desktop app). It holds the detailed backend + frontend standards the scoped `CLAUDE.md` files reference (`references/{backend,frontend}-standards.md`, plus `production-code-quality.md` + `architecture-update.md`).

---

## Where to look (map of scoped docs)

Full table + cross-cutting topic index: [`ARCHITECTURE.md`](./ARCHITECTURE.md).
Per-domain ownership: [`docs/domains/`](./docs/domains/).

| Working in… | Auto-loaded `CLAUDE.md` | Deep reference |
|---|---|---|
| `backend/**`                  | `backend/CLAUDE.md` | `backend/ARCHITECTURE.md` |
| `backend/app/routers/**`      | `backend/app/routers/CLAUDE.md` | — |
| `backend/app/services/**`     | `backend/app/services/CLAUDE.md` | — |
| `backend/app/models/**`       | `backend/app/models/CLAUDE.md` | — |
| `frontend/**`                 | `frontend/CLAUDE.md` | `frontend/ARCHITECTURE.md` |
| `frontend/app/(public)/**`    | `frontend/app/(public)/CLAUDE.md` | — |
| `frontend/app/(portal)/**`    | `frontend/app/(portal)/CLAUDE.md` | — |
| `frontend/app/(doctor)/**`    | `frontend/app/(doctor)/CLAUDE.md` | — |
| `frontend/app/(admin)/**`     | `frontend/app/(admin)/CLAUDE.md` | — |
| `frontend/app/(frontdesk)/**` | `frontend/app/(frontdesk)/CLAUDE.md` | — |
| `frontend/app/(lab)/**`       | `frontend/app/(lab)/CLAUDE.md` | — |

### Top-level reference docs (read ONLY on demand, not on every turn)

- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — 1-page system index
- [`CODE_DOCUMENTATION_REPORT.md`](./CODE_DOCUMENTATION_REPORT.md) — index into the modular `docs/` set
- [`docs/portals.md`](./docs/portals.md) — portal status + paths (single source of truth for portal inventory)
- [`docs/compliance.md`](./docs/compliance.md) — DPDP / audit / consent / RBAC, implementation-backed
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

- Skip the per-folder `CLAUDE.md` and rely on root context alone.
- Inline cross-cutting docs into a feature's `CLAUDE.md` (link to the deep doc instead).
- Add a TODO without an owner: `TODO(prashant): reason` not bare `TODO`.
- Write to `ARCHITECTURE.md` directly for a feature change — write to the scoped `backend/ARCHITECTURE.md` or `frontend/ARCHITECTURE.md`.
