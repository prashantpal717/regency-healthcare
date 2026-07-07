---
name: document-fullstack-codebase
description: >
  Regency Healthcare coding + documentation standards. Use when adding a
  feature, endpoint, component, service, portal page, or background job in
  this repo, or when running a documentation / code-quality audit. Invoke
  before coding any new feature (required by root CLAUDE.md).
allowed-tools: Read, Grep, Glob, Edit, MultiEdit, Write, Bash
---

# Regency Healthcare — Full-Stack Documentation & Code Quality Skill

> Root `CLAUDE.md` auto-loads on every turn — stack, hard rules, and slash
> commands are already in context. Cross-cutting mechanics (caregiver,
> migrations portability, i18n parity, HITL) auto-load from
> `.claude/rules/`. This skill covers **how to document** and **where to
> write it**.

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
   - `docs/` modular set (index: `docs/README.md`) — delivered features,
     API reference, schema, env vars, tests, TODOs, changelog
   See `references/architecture-update.md` for the per-change-type routing table.
5. **Doc updates happen only when the user requests them** (root CLAUDE.md
   workflow rule). During normal feature turns, document in the PR/commit
   summary; run `/doc-feature` at milestone end when asked.
6. **Preserve existing style.** Match repo formatting, naming, linting conventions.

---

## Workflow — follow this sequence exactly

### Step 1 · Scope

| Task type | Steps |
|-----------|-------|
| Document existing code | 2 → 3 → 4 → 5 → 6 |
| Add new feature | 2 → 3 → 4 → 5 → 6 (scoped arch docs only if user asked) |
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
| `references/report-template.md` | Standalone documentation-audit runs (Step 6 output) |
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

- **Documentation-audit run** → produce the report from
  `references/report-template.md`.
- **Feature work, docs requested** → update the scoped docs per
  `references/architecture-update.md`.
- **Feature work, docs not requested** → summarise in the PR/commit message
  only; touch no doc files (root CLAUDE.md workflow rule).
