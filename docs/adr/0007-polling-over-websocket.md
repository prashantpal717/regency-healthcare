# ADR-0007: Polling over WebSocket at MVP scale

- **Status:** Accepted
- **Date:** 2026-06-04 (back-filled)

## Context
Several surfaces need near-real-time updates (pharmacy lanes, counter
display, patient tracking, lab worklist). WebSockets add sticky-session
and multi-worker pub/sub complexity.

## Decision
Use interval polling at MVP scale (queue 5 s, counter-display 3 s,
inventory 60 s, audit 30 s). The one push surface — the live OPD tracker —
uses a single-worker in-process pub/sub broker (`queue_events.py`) behind
native `EventSource`, explicitly Redis-pluggable later.

## Consequences
- No sticky-session infra needed now; trivially horizontally scalable
  reads. Revisit if worker count or latency needs grow.
- Enforced by: `backend/ARCHITECTURE.md §12.10`,
  `frontend/app/(admin)/CLAUDE.md` (polling intervals).
