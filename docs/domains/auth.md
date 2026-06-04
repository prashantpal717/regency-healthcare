# Domain: Authentication & Access

Two sign-in flows, one JWT shape; consent + audit middleware wrap PHI paths.

| Layer | Owns |
|---|---|
| Router | `auth.py` (`/api/auth` — patient login→OTP, staff login, refresh, logout, change-password) |
| Services | `auth_service.py` (sign-in, JWT issue, OTP cache, password rotation) · `booking_identity.py` (OTP-verified guest identity) |
| Models | `user.py` (`UserRole` enum) · `consent.py` |
| Middleware | `RequestIDMiddleware` · `AuditMiddleware` (`/api/patients/*`) · `ConsentMiddleware` (`/api/patients/{id}/*`) |
| Dependencies | `get_current_user` · `get_current_patient` · `get_active_patient_id` · `get_current_doctor` · `get_current_admin` · `get_optional_user` |
| Frontend | `(public)/staff-login` · `(portal)/login`+`register` · Zustand `lib/store.ts` (token, role, acting-for) |
| API client | `authApi` · `staffAuthApi` · `patientAuthApi` |

**Key contracts**
- Patient: mobile+password → OTP → JWT (access 24h, refresh 30d, refresh allow-listed in Redis). Staff: username+password.
- "Oldest Patient wins" resolves a caregiver's self-Patient row.
- Roles: patient · doctor · admin · nurse · pharmacist · senior_pharmacist · inventory_manager · front_desk (+ billing roles cashier/billing_exec/finance).

**Deep docs:** [`backend/ARCHITECTURE.md §2,§3`](../../backend/ARCHITECTURE.md) · [`compliance.md`](../compliance.md).
