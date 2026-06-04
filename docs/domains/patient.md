# Domain: Patient

Self-service patient experience + the caregiver "acting-for" subsystem.

| Layer | Owns |
|---|---|
| Routers | `patients.py` (`/api/patients` — `/me/*` + legacy `/{id}/*`) · `caregivers.py` (`/api/caregiver`) |
| Services | `patient_service.py` (dashboard, vitals/meds, profile + consent stamping) · `caregiver_service.py` (relationships, OTP, `write_audit`, permissions) |
| Models | `patient.py` · `caregiver.py` · `consent.py` · `record.py` · `medication.py` |
| Schemas | `patient.py` (incl. `DPDP_POLICY_VERSION`) · `caregiver.py` |
| Frontend | `app/(portal)/**` · `caregiver/dependents/*` · `components/patient/*` · `components/caregiver/ProfileSwitcher` |
| API client | `portalApi` · `caregiverApi` · `patientAuthApi` |

**Key contracts**
- Identity on `/me/*` resolves via `get_active_patient_id` (caregiver-aware), never raw JWT claim.
- Every `["portal", …]` query key ends with `acting ?? "self"`.
- `X-Acting-For` omitted on `/caregiver/*` paths.

**Deep docs:** [`frontend/ARCHITECTURE.md §9`](../../frontend/ARCHITECTURE.md) · [`backend/ARCHITECTURE.md §3,§11`](../../backend/ARCHITECTURE.md) · consent → [`compliance.md`](../compliance.md).
