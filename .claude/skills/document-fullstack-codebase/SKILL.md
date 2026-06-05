---
name: document-fullstack-codebase
description: >
  Use this skill whenever work touches the Regency Healthcare full-stack
  repository — adding a feature, implementing an API endpoint, creating a
  component, service, portal page, or background job, running a documentation
  or code-quality audit, or updating scoped architecture docs. Invoke before
  coding any new feature (required by root CLAUDE.md). Trigger for partial
  tasks too: "add an endpoint", "build a portal page", "write a service",
  "document this module". When in doubt about whether to invoke it, invoke it —
  the skill is lightweight and improves every output.
allowed-tools: Read, Grep, Glob, Edit, MultiEdit, Write, Bash
---

# Regency Healthcare — Full-Stack Documentation & Code Quality Skill

> Root `CLAUDE.md` auto-loads on every turn — stack, portal inventory, hard
> rules, and slash commands are already in context. This skill focuses on
> **how to document** and **where to write it**.

---

## Documentation-specific rules

1. **Never alter runtime behaviour.** No logic, API contract, validation,
   query, or rendering change. Documentation and comments only.
2. **Read before writing.** Inspect the actual implementation; never guess.
3. **Comment the why, not the what.**
   `# Validate JWT before reading role claims — auth decisions must use
   only trusted token contents.` — not `# decode token`.
4. **Architecture docs are scoped — never write to the wrong file.**
   Root `ARCHITECTURE.md` is a 1-page index. Route content to:
   - `backend/ARCHITECTURE.md` — routes, services, models, jobs, AI endpoints
   - `frontend/ARCHITECTURE.md` — portal pages, components, portals, SSE
   - `CODE_DOCUMENTATION_REPORT.md` — delivered feature state, API tables,
     env vars, tests, TODOs, changelog
   See `references/architecture-update.md` for the per-change-type routing table.
5. **Every new feature updates the right scoped doc in the same PR.**
6. **Preserve existing style.** Match repo formatting, naming, linting conventions.

---

## Workflow — follow this sequence exactly

### Step 1 · Scope

| Task type | Steps |
|-----------|-------|
| Document existing code | 2 → 3 → 4 → 5 → 6 |
| Add new feature | 2 → 3 → 4 → 5 → **6 (scoped arch doc update required)** |
| Code quality audit | 2 → 3 (classify only) → 5 → 6 |
| Onboarding / review | Read scoped `CLAUDE.md` + `ARCHITECTURE.md` for the area, run Step 2, produce report |

### Step 2 · Scan

```
Glob("**/*.ts", "**/*.tsx", "**/*.py")
Read(scoped CLAUDE.md for the subsystem being worked in)
Read(scoped ARCHITECTURE.md when deep structural context is needed)
```

Priority (highest → lowest):
1. Auth / JWT / OTP / role-gate files
2. Service-layer business logic
3. AI streaming + HITL components
4. React Query hooks + Zustand store
5. FastAPI routers + Pydantic schemas
6. Database models + Alembic migrations
7. MSW mock handlers
8. Background jobs (APScheduler)

Skip: `node_modules/` `.next/` `dist/` `__pycache__/` `.venv/` lock files.

### Step 3 · Classify

Label each file before editing:

`route/page` · `component` · `hook` · `store` · `api-client` · `streaming`
· `auth/security` · `router/controller` · `service` · `model/schema`
· `background-job` · `llm-integration` · `test/mock`

Load the matching reference — **load only what applies to the current task**:

| Reference | Load when |
|-----------|-----------|
| `references/frontend-standards.md` | `.ts` / `.tsx`, components, hooks, stores, SSE consumers, MSW handlers |
| `references/backend-standards.md` | `.py`, routers, services, models, schemas, AI clients, jobs |
| `references/architecture-update.md` | Any new route · model · component · service · AI endpoint · background job · portal · config key |
| `references/production-code-quality.md` | Every file you touch |

### Step 4 · Document

For each file:
1. Add or update **module-level** doc block (see reference for format).
2. Add **function / component / class** docstrings for non-trivial logic.
3. Add **inline comments** only for non-obvious logic, security decisions,
   edge cases, or integration contracts.
4. Add **API contract comments** for every FastAPI route and SSE endpoint.
5. Flag TODOs as `TODO(owner): reason` — never bare `TODO`.

### Step 5 · Verify

```bash
# Frontend
cd frontend && npx tsc --noEmit && npm run lint

# Backend
cd backend && pytest -q
```

Check `package.json` and `pyproject.toml` first. Do not invent commands.
Confirm: no logic changed · comments accurate · formatting valid.

### Step 6 · Produce outputs

**Always produce** → an update to `CODE_DOCUMENTATION_REPORT.md` or the
standalone report template below (for documentation-audit runs).

**If any new feature was added** → update the right scoped architecture docs
per `references/architecture-update.md`.

---

## `CODE_DOCUMENTATION_REPORT.md` template

Use for standalone documentation audit runs. For feature work, update
`CODE_DOCUMENTATION_REPORT.md` directly under its relevant section.

```md
# Code Documentation Report — Regency Healthcare

Generated: <date>

## 1. Executive Summary
<What was documented/changed and why.>

## 2. Areas Scanned
| Area | Path | Role | Status |
|------|------|------|--------|
| Frontend | `<path>` | `<role>` | Updated / Reviewed / Skipped |
| Backend  | `<path>` | `<role>` | Updated / Reviewed / Skipped |

## 3. Frontend Changes
### Components
- `<file>` — <what was added>

### Hooks & State
- `<file>` — <what was added>

### API, Streaming & Auth
- `<file>` — <what was added>

## 4. Backend Changes
### Routers
- `<file>` — <what was added>

### Services
- `<file>` — <what was added>

### Models & Schemas
- `<file>` — <what was added>

### AI / Auth / Cache / Jobs
- `<file>` — <what was added>

## 5. Files Updated
| File | Change | Notes |
|------|--------|-------|
| `<file>` | Comments / Docstrings / Module docs | <notes> |

## 6. Assumptions Captured
- <assumption>

## 7. Security Areas Documented
- JWT / OTP / role-gate
- Sensitive logging restrictions
- LLM HITL gate — no auto-save
- Patient data minimisation
- DPDP / IT Act consent capture

## 8. Scoped Docs Updated
- [ ] `backend/ARCHITECTURE.md` — sections updated: <list>
- [ ] `frontend/ARCHITECTURE.md` — sections updated: <list>
- [ ] `CODE_DOCUMENTATION_REPORT.md` — feature entry added / updated
- [ ] Root `ARCHITECTURE.md` — only if cross-cutting plumbing changed

## 9. Follow-Up Recommendations
- <recommendation>

## 10. Verification Checklist
- [ ] No business logic changed
- [ ] No secrets in comments
- [ ] Comments explain intent (why, not what)
- [ ] All public APIs and endpoints have contract comments
- [ ] Auth + role checks documented
- [ ] LLM streaming and HITL behaviour documented
- [ ] i18n keys added in both en.ts and hi.ts
- [ ] Scoped architecture docs updated (required for new features)
- [ ] Report reflects actual files changed
```
