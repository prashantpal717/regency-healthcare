# Domain: Blood Bank

Self-contained blood-bank subsystem (Phases 0–3b): donor registry → donation → component separation → ABO+TTI screening (officer HITL release) → FEFO inventory → clinical loop (request → reserve compatible → crossmatch HITL → issue + billing charge → transfusion → haemovigilance) → analytics/alerts/exports → donation camps, plus public availability + patient surfaces.

| Layer | Owns |
|---|---|
| Routers | `blood_bank.py` (`/api/blood-bank/*`, roles `blood_bank_technician`/`blood_bank_officer`/`admin` via shell guard + `get_optional_user`; `me/*` caregiver-aware; `public/*` unauthenticated) |
| Services | `blood_donor_service.py` · `blood_inventory_service.py` · `blood_request_service.py` · `blood_analytics_service.py` · `blood_camp_service.py` |
| Models | `blood_bank.py` — `BloodDonor` · `BloodDonation` · `DonationScreening` · `BloodUnit` · `BloodRequest` · `BloodCrossmatch` · `BloodTransfusion` · `TransfusionReaction` · `BloodCamp` + enums |
| Migrations | `0038` (donors/donations/screening/units) · `0039` (requests/crossmatch/transfusion/reaction) · `0040` (camps + `donations.camp_id`) |
| Frontend | `app/(blood-bank)/blood-bank/*` · public `(public)/blood-availability` · patient `(portal)/portal/blood` |
| API client | `bloodBankApi` |

**Key contracts**
- Donors are a **separate entity** with an optional `patient_id` link — not a Patient subtype.
- **Two HITL release gates, no auto-release:** screening release (reactive TTI marker disables Accept) and crossmatch sign-off (incompatible disables Accept). Compatibility is enforced at reservation (red-cell vs plasma vs platelet ABO/Rh matrix) and again at the human crossmatch.
- Units are FEFO-issued; expiry is component-specific and swept lazily on inventory reads. Money on issue is **integer paise** (`ChargeSource.blood_bank`).
- DPDP donor consent (policy version + timestamp); every mutation writes `audit_logs`; patient reads resolve via `get_active_patient_id` (`X-Acting-For`).
- TTI panel + shelf life align with Drugs & Cosmetics Act / NABH; CSV registers align with eRaktKosh. DLT-SMS dispatch of alerts is deferred.

**Deep docs:** [`backend/ARCHITECTURE.md §13`](../../backend/ARCHITECTURE.md) · [`frontend/app/(blood-bank)/CLAUDE.md`](../../frontend/app/(blood-bank)/CLAUDE.md) · tables `database_schema.md §3.12` · endpoints `api_reference.md §2.19`.
