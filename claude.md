# Regency Healthcare — Root Claude Code Context

This file is auto-loaded on every turn. Keep it small. Scope-specific
rules live in the folder-level `CLAUDE.md` files Claude Code loads as
you navigate into them.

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
   write to `audit_logs`. See `docs/compliance.md` (TODO) or the
   backend/frontend compliance sections until that exists.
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

---

## Where to look (map of scoped docs)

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

### Top-level reference docs (read ONLY on demand, not on every turn)

- [`Architecture.md`](./Architecture.md) — 1-page system overview
- [`CODE_DOCUMENTATION_REPORT.md`](./CODE_DOCUMENTATION_REPORT.md) — Index of features, API reference, schemas
- [`docs/portals.md`](./docs/portals.md) — Portal status and paths list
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
- Write to `Architecture.md` directly — write to the scoped `backend/ARCHITECTURE.md` or `frontend/ARCHITECTURE.md`.
