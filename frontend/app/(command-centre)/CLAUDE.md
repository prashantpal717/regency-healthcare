# AI Voice Command Centre — Claude Code Context

<!-- Added 2026-07-07 (ADR 0008) — this route group previously had no scoped
     context. Source of truth: frontend/ARCHITECTURE.md §11.9. -->

The `(command-centre)` route group — staff dashboard for the **Aria-Voice**
telephony agent (sidecar in `voice/`, port 8001). Single tabbed page
`/command-centre`; light theme aligned with the staff portals.

## Local Inventory

| Tab (one page: `command-centre/page.tsx`) | Data |
|---|---|
| Overview — KPIs, volume chart, language donut, peak hours, intent/sentiment | `voiceApi.overview(windowDays)` |
| Live Calls — active-call cards + turn-by-turn live transcript | SSE `EventSource(voiceApi.liveStreamUrl(token))` + `liveSnapshot` |
| Call History — server-filtered table + per-call drill-down (transcript, analytics, consent) | `voiceApi.calls` / `voiceApi.call(id)` |
| Agent Health — Sarvam/Exotel/local telemetry + derived alerts | `voiceApi.health` |

## Local Invariants

1. **Guard wrap:** `<AdminGuard allow={["command_centre","admin"]}
   portal="command-centre">`.
2. **API:** all calls via `voiceApi`; hooks in `lib/hooks/useVoice.ts` with
   `["voice", …]` query keys; 15–20 s polling.
3. **i18n:** strings under `t.commandCentre.*` in both `en.ts` and `hi.ts`.
4. **Real data only — no MSW mocks** for this portal.
5. **Reuse the analytics suite** (`StatCard`, hand-built SVG charts,
   `DataTable`, `Dialog`, `Select`) — don't add a chart library.

Deep reference: [`frontend/ARCHITECTURE.md`](../../ARCHITECTURE.md) §11.9 ·
backend design [`backend/ARCHITECTURE.md`](../../../backend/ARCHITECTURE.md) §16 ·
sidecar [`voice/CLAUDE.md`](../../../voice/CLAUDE.md).
