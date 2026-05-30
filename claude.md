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

- **New feature work** → invoke `/document-fullstack-codebase` skill before coding.
- **Bug fix / debugging** → skip the skill, fix directly.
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

### Top-level reference docs (read on demand, not on every turn)

- [`Architecture.md`](./Architecture.md) — 1-page system overview + portal index
- [`CODE_DOCUMENTATION_REPORT.md`](./CODE_DOCUMENTATION_REPORT.md) — delivered features, full API reference, data models, env vars, scripts, tests, TODOs
- [`README.md`](./README.md) — quick-start, demo credentials, Make commands

---

## Slash commands (workflow accelerators in `.claude/commands/`)

| Command | Use when |
|---|---|
| `/add-endpoint <domain>`      | Adding a backend route — scaffolds router + service + schema + tests + migration if needed |
| `/add-portal-page <portal> <name>` | Adding a frontend page — scaffolds with all conventions baked in |
| `/new-portal <name>`          | Bootstrapping a whole new portal folder |
| `/doc-feature <feature>`      | Updating docs after a feature lands — writes to the right scoped file |
| `/audit-portal <portal>`      | Verifying a portal follows its own CLAUDE.md (cache keys, AdminGuard, i18n parity) |

---

## Active portal inventory

| Portal | Status | Folder |
|---|---|---|
| Public marketing site         | ✅ Live | `frontend/app/(public)/` |
| Patient portal                | ✅ Live | `frontend/app/(portal)/portal/` |
| Caregiver subsystem (in patient portal) | ✅ Live | `frontend/app/(portal)/portal/caregiver/` |
| Doctor portal                 | ✅ Live | `frontend/app/(doctor)/doctor/` |
| Operations dashboard          | ✅ Live | `frontend/app/(admin)/operations/` |
| Pharmacy portal (MVP B1–B4)   | ✅ Live | `frontend/app/(admin)/pharmacy/` — main + `dispense/[id]` + `counter-display` (public) + `audit` |
| Patient pharmacy tracking     | ✅ Live | `frontend/app/(portal)/portal/pharmacy-orders/[id]/` |
| Nurse portal                  | 🟡 UI only (backend pending) | `frontend/app/(admin)/nurse/` |
| Admin / grievance / staff hub | ✅ Live | `frontend/app/(admin)/admin/`, `staff-portal/` |
| Employee portal               | ⬜ Planned | — |
| Lab & diagnostic portal       | ⬜ Planned | — |
| Inventory portal              | ⬜ Planned | — |
| Front-desk portal             | ⬜ Planned | — |
| Super-admin portal            | ⬜ Planned | — |
| Vendor / Supplier portal      | ⬜ Planned | — |
| Blood Bank portal             | ⬜ Planned | — |
| Analytics / BI Dashboard      | ⬜ Planned | — |
| CSSD portal                   | ⬜ Planned | — |
| Referral Management           | ⬜ Planned | — |
| Dietitian / Nutrition portal  | ⬜ Planned | — |
| Billing & Finance portal      | ⬜ Planned | — |
| Insurance / TPA portal        | ⬜ Planned | — |
| OT Management portal          | ⬜ Planned | — |

When adding a planned portal, run `/new-portal <name>` — it scaffolds
the folder + `CLAUDE.md` + layout + sample page following all
established conventions.

---

## Never do

- Skip the per-folder `CLAUDE.md` and rely on root context alone.
- Inline cross-cutting docs into a feature's `CLAUDE.md` (link to the deep doc instead).
- Add a TODO without an owner: `TODO(prashant): reason` not bare `TODO`.
- Write to `Architecture.md` directly — write to the scoped `backend/ARCHITECTURE.md` or `frontend/ARCHITECTURE.md`. The root is a 1-page index only.
