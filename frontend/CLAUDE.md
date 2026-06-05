# Frontend — Claude Code Context

Refer to the `document-fullstack-codebase` skill for comprehensive frontend standards (components, state, query keys, i18n, MSW).

Deep reference: [`frontend/ARCHITECTURE.md`](./ARCHITECTURE.md).

---

## Workflow Commands

| Task | Command |
|---|---|
| Run tests / Type-check     | `cd frontend && npm run typecheck` |
| Run linter                 | `cd frontend && npm run lint` |
| Start dev (real backend)   | `cd frontend && npm run dev` |
| Start dev (MSW mocked)     | `cd frontend && npm run dev:mock` |
| Build project              | `cd frontend && npm run build` |
| Bootstrap a new portal page| `/add-portal-page <portal> <name>` |
| Audit portal standards     | `/audit-portal <portal>` |

---

## Documentation updates (Only when explicitly requested by user)

| You added… | Document in (only when requested) |
|---|---|
| A new page in a route group | The page list in that group's `CLAUDE.md` |
| A new shared component | `frontend/ARCHITECTURE.md` component map |
| A new `xxxApi` block in `lib/api.ts` | `frontend/ARCHITECTURE.md` API client section |
| A new i18n namespace | Both `en.ts` and `hi.ts` (mandatory) |
| A new Zustand slice | `frontend/ARCHITECTURE.md` state section |
| A new MSW handler | inline in `mocks/handlers.ts`, or a `mocks/handlers/<domain>.ts` split imported into the barrel |

Run `/doc-feature <feature>` to update all the right places at once.
