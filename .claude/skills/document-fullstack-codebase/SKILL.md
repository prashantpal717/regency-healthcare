---
name: document-fullstack-codebase
description: Authoritative backend (FastAPI) and frontend (Next.js) coding, documentation, and database standards for the Regency Healthcare monorepo. Use when writing or reviewing backend routers/services/models/migrations, frontend portal pages/components/state/i18n, or when a scoped CLAUDE.md says "refer to the document-fullstack-codebase skill". Routes you to the right reference and keeps new code consistent with established conventions.
---

# Regency Healthcare — Full-stack Standards

This skill is the single source of truth for the detailed coding,
documentation, and database standards that the scoped `CLAUDE.md` files
across the repo defer to. The scoped files carry the short
anti-pattern list; this skill carries the full conventions.

> Implementation is always the source of truth. If a standard here ever
> disagrees with shipped code, fix whichever is wrong — never document a
> convention the code doesn't follow.

## When to load which reference

| You're working on… | Read |
|---|---|
| Routers, services, models, schemas, migrations, background jobs, AI graphs | [`references/backend-standards.md`](./references/backend-standards.md) |
| Portal pages, shared components, Zustand/Query state, i18n, MSW, SSE, guards | [`references/frontend-standards.md`](./references/frontend-standards.md) |

## Non-negotiables (mirror of root `CLAUDE.md` hard rules)

1. **HITL gate** — no AI-generated mutation auto-saves (SOAP, e-Rx,
   discharge summaries, health insights, lab interpretation).
2. **Portable ORM types only** — `sa.Uuid`, `sa.JSON`, `sa.String`,
   `sa.Float`. No `sqlalchemy.dialects.postgresql.*` (breaks SQLite tests).
3. **DPDP + IT Act** — consent captured with timestamp + policy version;
   patient-data mutations land in `audit_logs`. See `docs/compliance.md`.
4. **i18n parity** — every user-facing string in both `en.ts` and `hi.ts`.
5. **No secrets / PII** in code, comments, logs, or examples.

## Documentation routing

When a change lands and docs are explicitly requested, route updates with
`/doc-feature <feature>`. The destination map lives in
`.claude/commands/doc-feature.md`. Never write feature-level detail into
the root `ARCHITECTURE.md` (it is a 1-page index) or `CLAUDE.md`.
