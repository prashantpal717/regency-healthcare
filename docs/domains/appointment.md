# Domain: Appointment

Dual-mode booking — OPD tokens (capacity queue) + Teleconsult slots — across public, portal, and front-desk entry points.

| Layer | Owns |
|---|---|
| Routers | `appointments.py` (`/api/appointments` — slots, `/opd` token, `/slot`, `/{id}/tracker`, `/identify`) · `sessions.py` (`/{id}/stream`) |
| Services | `appointment_service.py` · `opd_booking_service.py` · `opd_session_service.py` · `teleconsult_slot_service.py` · `booking_guard.py` · `booking_identity.py` · `opd_tracker_service.py` |
| Models | `appointment.py` · `slot.py` · `opd_session.py` |
| Schemas | `appointment.py` · `opd_booking.py` · `doctor_queue.py` |
| Frontend | `(portal)/appointments/*` (+ live tracker) · `(public)/doctors/[id]` booking tabs · `(frontdesk)/book` · `components/doctors/OpdBookingPanel` |
| API client | `appointmentsApi` · `sessionsApi` |

**Key contracts**
- One booking gate: `booking_guard.assert_can_book` (overlap → no-show ≥3/7d → active cap ≤3/7d); walk-ins bypass with `overlap_warning`.
- Booking paths are caregiver-aware (`X-Acting-For`); domain errors → 409.

**Deep docs:** [`dual-mode-scheduling-design.md`](../dual-mode-scheduling-design.md) · [`backend/ARCHITECTURE.md §4,§5`](../../backend/ARCHITECTURE.md).
