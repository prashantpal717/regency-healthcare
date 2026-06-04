# Domain: Doctor

Doctor portal: OPD queue, clinical canvas, schedule + availability, live token queue.

| Layer | Owns |
|---|---|
| Routers | `doctors.py` (public directory + `/{id}/sessions`) · `doctor_portal.py` (`/api/doctor`, 60+ endpoints) · `sessions.py` (SSE queue stream) |
| Services | `doctor_service.py` · `doctor_availability_service.py` · `opd_booking_service.py` · `opd_session_service.py` · `doctor_queue_service.py` · `opd_tracker_service.py` · `doctor_analytics_service.py` · `queue_events.py` · `teleconsult_slot_service.py` |
| Models | `doctor.py` · `doctor_availability.py` · `doctor_analytics.py` · `opd_session.py` · `slot.py` |
| Frontend | `app/(doctor)/**` · `components/doctor/*` (shell, queue, canvas, notes, prescription, ai, ipd, schedule) |
| API client | `doctorsApi` · `doctorPortalApi` · `doctorAiApi` · `doctorQueueApi` · `availabilityApi` · `scheduleApi` · `ipdApi` · `sessionsApi` |

**Key contracts**
- All AI output streams into `<AIOutputReview>` (HITL); signed SOAP notes are immutable (amend only).
- Schedule is availability-driven; OPD token issuance is atomic (`SELECT … FOR UPDATE`).

**Deep docs:** [`frontend/ARCHITECTURE.md §8`](../../frontend/ARCHITECTURE.md) · [`backend/ARCHITECTURE.md §4,§5`](../../backend/ARCHITECTURE.md) · scheduling → [`dual-mode-scheduling-design.md`](../dual-mode-scheduling-design.md).
