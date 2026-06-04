# ADR-0006: Keep formal booking out of Aria's consent gate

- **Status:** Accepted (reverses the M13 approach)
- **Date:** 2026-06-04 (back-filled; revert shipped in M18)

## Context
An earlier iteration (M13) routed the public "Book Appointment" CTAs
through `openAriaWithBooking()` so consent + booking shared one gate.
Routing the formal booking through a chatbot's consent gate confused
users.

## Decision
Public "Book Appointment" CTAs go directly to the doctor profile slot
picker. Aria keeps its own in-chat `BookingFlow` with its own DPDP consent
gate (fired when Aria opens) — intentionally separate from the formal
booking's consent (captured at registration / per-appointment).

## Consequences
- Two consent surfaces by design; do not re-merge them.
- Enforced by: `frontend/ARCHITECTURE.md §3` ("Booking-flow entry points").
