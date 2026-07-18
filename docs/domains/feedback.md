# Feedback Ecosystem — Domain Index

One shared feedback engine spanning patient, employee, doctor, and
leadership surfaces. Deep design + phase plan:
[`docs/feedback-ecosystem-design.md`](../feedback-ecosystem-design.md).
Delivered summary: [`docs/features_delivered.md §1.28`](../features_delivered.md).

| Layer | Owner |
|---|---|
| Routers | `backend/app/routers/feedback.py` — five surfaces: `admin_router` (`/api/feedback/admin/*`, builder + 360 slates + summaries), `public_router` (`/api/feedback/*`, tokenised survey + patient-portal list), `employee_router` (`/api/feedback/employee/*`, ESS surveys + recognition + my-360), `doctor_router` (`/api/feedback/doctor/*`, ops-flags + digest), `xm_router` (`/api/feedback/xm/*`, leadership) |
| Services | `feedback_admin_service` (question bank, templates + i18n publish gate, trigger rules, service edges, k-anon summaries) · `feedback_service` (trigger engine, journey assembler, tokenised submit + detractor loop, cycles, lifecycle sweep, ops-flags, doctor digest) · `feedback_360_service` (slates, anonymity floors, HITL synthesis) · `feedback_xm_service` (overview, matrix, themes, recovery queue, implicit ingestion) |
| Models | `backend/app/models/feedback.py` — 12 tables across migrations `0077`–`0079` (definition / collection / derived / graph / 360). Field catalogue: [`docs/database_schema.md`](../database_schema.md) |
| Jobs | `backend/app/tasks/feedback_lifecycle.py` — 30-min sweep: remind/expire + employee cycles + implicit-signal ingestion |
| Clinical hooks | `doctor_queue_service.complete_current` + `doctor_portal.update_queue_status` (appointment) · `ipd_admissions.finalize_discharge` (discharge) · `grievance.update_grievance_status` ("you said, we did") — all best-effort, never raise into clinical flow |
| Frontend | Public wizard `app/(public)/feedback/[token]/` · patient card `components/patient/FeedbackInviteCard.tsx` · ESS cards `components/employee/EssFeedbackCards.tsx` · doctor cards `components/doctor/DoctorFeedbackCards.tsx` · admin builder `app/(admin)/admin/feedback/` (7 tabs) · XM centre `app/(admin)/analytics/experience/` |
| API blocks | `feedbackApi` · `feedbackPublicApi` · `feedbackPortalApi` · `feedbackEmployeeApi` · `feedbackGraphApi` · `feedback360Api` · `feedbackDoctorApi` · `feedbackXmApi` (`frontend/lib/api.ts`) |
| i18n | `t.feedbackAdmin` · `t.feedbackSurvey` · `t.xm` · `t.portal.feedbackCard` · `t.employee.feedback` · `t.doctor.feedback` (en + hi) |
| Config | `FEEDBACK_GLOBAL_CAP_DAYS` (patient fatigue governor) · `FEEDBACK_K_MIN` (k-anonymity floor) — [`docs/config_and_env.md`](../config_and_env.md) |
| Tests | `backend/tests/test_feedback_{foundation,phase1,phase2,phase3,phase4,phase5}.py` (40 tests) |

Key invariants (enforced in code, listed here for orientation):
i18n-parity publish gate on templates · single-use unguessable tokens as
the only public auth · DPDP consent version required for patient
submissions · detractor → grievance-queue recovery in the same
transaction · k-anonymity applied in the query layer for every caller ·
AI narratives (360 synthesis) HITL-gated, never auto-visible.
