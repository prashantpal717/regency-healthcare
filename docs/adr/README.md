# Architecture Decision Records (ADRs)

Short, immutable records of significant, hard-to-reverse decisions and
**why** they were made — so a future reader (human or Claude) doesn't
re-litigate a settled trade-off or accidentally reverse one.

These ADRs were back-filled on 2026-06-04 from decisions already locked
in the codebase and existing docs. Each is traceable to implementation.

| # | Decision | Status |
|---|---|---|
| [0001](./0001-monorepo-independent-portals.md) | Monorepo of independently-deployable portals | Accepted |
| [0002](./0002-portable-orm-types.md) | Portable ORM types only (Postgres prod / SQLite tests) | Accepted |
| [0003](./0003-hitl-gate-for-ai.md) | Human-in-the-loop gate on every AI mutation | Accepted |
| [0004](./0004-money-as-integer-paise.md) | Store money as integer paise | Accepted |
| [0005](./0005-caregiver-acting-for-header.md) | Caregiver context via `X-Acting-For` + cache-key suffix | Accepted |
| [0006](./0006-aria-booking-consent-separation.md) | Keep formal booking out of Aria's consent gate | Accepted (reversed M13) |
| [0007](./0007-polling-over-websocket.md) | Polling over WebSocket at MVP scale | Accepted |
| [0008](./0008-documentation-architecture-refactor.md) | Tiered documentation / context architecture | Accepted |

## Writing a new ADR
Copy [`template.md`](./template.md), number it sequentially, fill in
Context / Decision / Consequences, and add a row above. Never edit an
accepted ADR's decision — supersede it with a new one.
