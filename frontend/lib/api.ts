/**
 * Typed HTTP client and domain type catalogue for the Regency Healthcare API.
 *
 * This file is the single source of truth for every request shape, response
 * shape, and API function the frontend uses.  MSW handlers import the same
 * interfaces, so a contract drift causes a TS error immediately.
 *
 * Architecture
 * ------------
 * A thin `request<T>()` wrapper sits on top of `fetch`.  It:
 *   1. Reads the bearer token from the Zustand store on every call,
 *   2. Prefixes all paths with `/api` (Next.js rewrites to the backend),
 *   3. Throws `ApiError` (with HTTP status) for non-2xx responses,
 *   4. Handles 204 No Content gracefully.
 *
 * Convenience helpers `get`, `post`, `patch` reduce boilerplate. SSE
 * endpoints that stream AI output are exposed as plain URL constants
 * (e.g. `doctorAiApi.briefUrl`) consumed by `streamSSE<T>()`.
 *
 * Organisation
 * ------------
 * - **API namespaces** (top half) — grouped by domain: auth, hospitals,
 *   doctors, appointments, portal, operations, pharmacy, doctor portal,
 *   schedule, etc.
 * - **Domain interfaces** (bottom half) — all exported so components and
 *   MSW handlers can import them by name.
 */

import { useAppStore } from "@/lib/store";

const BASE = "/api";

class ApiError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Single-flight refresh promise — when multiple in-flight requests all hit
 * 401 at once, only one POST /auth/refresh actually fires; the rest await
 * the same promise and retry with the same new access token.
 */
let _refreshInFlight: Promise<string | null> | null = null;

/** Endpoints that must NEVER trigger the refresh retry — calling refresh
 *  recursively on a failed refresh would loop forever, and the login
 *  endpoints are pre-auth by definition. */
const _NO_REFRESH_PATHS = new Set<string>([
  "/auth/refresh",
  "/auth/logout",
  "/auth/otp/send",
  "/auth/otp/verify",
  "/auth/patient/login",
  "/auth/patient/register",
  "/auth/staff/login",
]);

async function _tryRefreshToken(): Promise<string | null> {
  if (_refreshInFlight) return _refreshInFlight;

  const store = useAppStore.getState();
  const rt = store.refreshToken;
  if (!rt) return null;

  _refreshInFlight = (async () => {
    try {
      const res = await fetch(`${BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: rt }),
      });
      if (!res.ok) return null;
      const data = (await res.json()) as { access_token?: string };
      if (data?.access_token) {
        // Refresh the access token only. Refresh token itself is not
        // rotated (matches the backend behaviour documented in auth.py).
        useAppStore.setState({ token: data.access_token });
        return data.access_token;
      }
      return null;
    } catch {
      return null;
    } finally {
      _refreshInFlight = null;
    }
  })();

  return _refreshInFlight;
}

/** Hard sign-out used when the refresh path also fails. We avoid importing
 *  ``useSignOut`` here because that's a React hook — this fires from raw
 *  fetch code where hooks aren't valid. Redirect happens via
 *  ``window.location`` so callers don't race with React Query's retry. */
function _forceSignOut() {
  if (typeof window === "undefined") return;
  useAppStore.getState().clearAuth();
  // Avoid bouncing the user if they're already on a login screen.
  const path = window.location.pathname;
  if (path.startsWith("/portal") && !path.startsWith("/portal/login")) {
    window.location.replace("/portal/login?reason=expired");
  } else if (path.startsWith("/doctor") || path.startsWith("/admin")) {
    window.location.replace("/staff-login?reason=expired");
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  isRetry = false,
): Promise<T> {
  const state = useAppStore.getState();
  const token = state.token;
  // Caregiver "acting-for" context — when set, every API call carries
  // the dependent's patient_id so the backend's get_active_patient_id
  // dependency resolves to the dependent (instead of the caller's own
  // patient_id from the JWT). The header is omitted for caregiver-own
  // endpoints (``/api/caregiver/*``) so the caregiver-mgmt UI always
  // operates against the signed-in user's identity.
  const acting = state.activeDependentId;
  const skipActing = path.startsWith("/caregiver/");
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(init.headers ?? {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(acting && !skipActing ? { "X-Acting-For": acting } : {}),
  };

  const res = await fetch(`${BASE}${path}`, { ...init, headers });

  // Auto-recover from an expired access token — try refresh once, then
  // replay the original request with the new bearer. Skip the dance for
  // auth endpoints and for the retry itself (no infinite loops).
  if (res.status === 401 && !isRetry && !_NO_REFRESH_PATHS.has(path)) {
    const fresh = await _tryRefreshToken();
    if (fresh) {
      return request<T>(path, init, true);
    }
    // Refresh failed too → session is genuinely dead. Redirect to login
    // and surface a clean "session expired" message instead of the raw
    // backend "Invalid or expired token" string.
    _forceSignOut();
    throw new ApiError(401, "Session expired — please sign in again.");
  }

  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new ApiError(res.status, text);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/**
 * Same as ``request`` but also returns the raw ``Response`` so callers can
 * read custom headers (``X-Total-Count`` for paginated endpoints, in
 * particular). Used by ``doctorsApi.listPage`` to render an accurate page
 * navigator without issuing a separate count request.
 */
async function requestWithMeta<T>(
  path: string,
  init: RequestInit = {},
  isRetry = false,
): Promise<{ data: T; res: Response }> {
  const state = useAppStore.getState();
  const token = state.token;
  const acting = state.activeDependentId;
  const skipActing = path.startsWith("/caregiver/");
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(init.headers ?? {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(acting && !skipActing ? { "X-Acting-For": acting } : {}),
  };

  const res = await fetch(`${BASE}${path}`, { ...init, headers });

  // Same 401 → refresh → retry policy as ``request``.
  if (res.status === 401 && !isRetry && !_NO_REFRESH_PATHS.has(path)) {
    const fresh = await _tryRefreshToken();
    if (fresh) {
      return requestWithMeta<T>(path, init, true);
    }
    _forceSignOut();
    throw new ApiError(401, "Session expired — please sign in again.");
  }

  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new ApiError(res.status, text);
  }
  const data = res.status === 204 ? (undefined as T) : ((await res.json()) as T);
  return { data, res };
}

const get = <T>(path: string) => request<T>(path);
const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });
const patch = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "PATCH", body: JSON.stringify(body) });
const put = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "PUT", body: JSON.stringify(body) });
// DELETE helper. Backend returns 204 No Content → request() resolves to
// undefined, so callers type this as `del<void>(...)`.
const del = <T>(path: string) =>
  request<T>(path, { method: "DELETE" });

/**
 * Fetch a plain-text / CSV endpoint with the bearer token, returning the raw
 * body — for statutory file downloads (ECR / ESIC / 24Q / Form 16 Part B)
 * that aren't JSON. Callers turn the string into a Blob to trigger download.
 */
async function getText(path: string): Promise<string> {
  const token = useAppStore.getState().token;
  const res = await fetch(`${BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!res.ok) throw new Error("Download failed");
  return res.text();
}

// ── Auth ──────────────────────────────────────────────────────────────────────
//
// Patient auth is a two-step flow:
//   1. `patientAuthApi.login(mobile, password)` — verifies credentials and
//      asks the backend to dispatch an OTP. No JWT is returned yet.
//   2. `authApi.verifyOtp(mobile, otp)` — consumes the OTP and returns the
//      access + refresh tokens.
//
// `patientAuthApi.register` is the self-service sign-up path; it skips the
// OTP step on first session because the user just typed both their mobile
// and password (mobile ownership is implicitly verified by clicking through
// the confirmation screen the next time they sign in).

export interface PatientTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  patient_id: string | null;
  role: "patient";
}

export interface PatientLoginResponse {
  next_step: "otp";
  message: string;
  expires_in: number;
}

/**
 * Address + DPDP consent fields added May 2026 to the patient
 * sign-up payload. The backend treats `consent_data_processing` as
 * required and rejects the request with HTTP 400 if it isn't true.
 * Address fields are all optional at the API layer; the registration
 * form enforces city + pincode client-side so we capture enough for
 * facility routing on every new account.
 */
export interface PatientAddressInput {
  address_line1?: string | null;
  address_line2?: string | null;
  landmark?:      string | null;
  city?:          string | null;
  district?:      string | null;
  state?:         string | null;
  country?:       string | null;
  pincode?:       string | null;
}

export interface PatientRegisterRequest extends PatientAddressInput {
  mobile: string;
  password: string;
  full_name: string;
  // Required — self-registration is gated at 18+ (backend rejects DOBs
  // implying a younger age; minors go through the caregiver "add
  // dependent" flow instead, which never grants a login of their own).
  date_of_birth: string;                  // YYYY-MM-DD
  gender?: "male" | "female" | "other" | null;
  blood_group?: string | null;
  email?: string | null;
  conditions?: string[];
  allergies?: string[];
  emergency_contact?: { name?: string; relation?: string; phone?: string } | null;

  // DPDP Act 2023 consents. `consent_data_processing` must be `true`
  // for the request to succeed.
  consent_data_processing: boolean;
  consent_marketing?:      boolean;
  consent_abdm_sharing?:   boolean;
}

export const authApi = {
  sendOtp: (mobile: string) => post<{ message: string }>("/auth/otp/send", { mobile }),
  verifyOtp: (mobile: string, otp: string) =>
    post<PatientTokenResponse>("/auth/otp/verify", { mobile, otp }),
};

export interface PatientProfileUpdate extends PatientAddressInput {
  full_name?: string;
  date_of_birth?: string | null;          // YYYY-MM-DD
  gender?: "male" | "female" | "other" | null;
  blood_group?: string | null;
  conditions?: string[];
  allergies?: string[];
  emergency_contact?: { name?: string; relation?: string; phone?: string } | null;

  // Patient can toggle these from the profile page; the data-processing
  // consent is intentionally NOT exposed here — withdrawing it goes
  // through a dedicated account-deletion flow.
  consent_marketing?:    boolean;
  consent_abdm_sharing?: boolean;
}

export const patientAuthApi = {
  login: (mobile: string, password: string) =>
    post<PatientLoginResponse>("/auth/patient/login", { mobile, password }),
  register: (body: PatientRegisterRequest) =>
    post<PatientTokenResponse>("/auth/patient/register", body),
  resendOtp: (mobile: string) =>
    post<{ message: string; expires_in: number }>("/auth/otp/send", { mobile }),
  changePassword: (oldPassword: string, newPassword: string) =>
    post<{ message: string }>("/auth/patient/change-password", {
      old_password: oldPassword,
      new_password: newPassword,
    }),
  /**
   * Forgot-password — 3-step self-service recovery (no session required):
   *   1. requestReset(mobile)       — sends an OTP if the mobile is registered.
   *   2. verifyReset(mobile, otp)   — exchanges the OTP for a reset token.
   *   3. resetPassword(token, pw)   — sets the new password.
   * Step 1 always returns the same message regardless of whether the
   * mobile exists (enumeration-safe) — don't use its response to branch UI.
   */
  requestPasswordReset: (mobile: string) =>
    post<{ message: string; expires_in: number }>("/auth/forgot-password/request", { mobile }),
  verifyPasswordReset: (mobile: string, otp: string) =>
    post<{ reset_token: string; expires_in: number }>("/auth/forgot-password/verify", { mobile, otp }),
  resetPassword: (resetToken: string, newPassword: string) =>
    post<{ message: string }>("/auth/forgot-password/reset", {
      reset_token: resetToken,
      new_password: newPassword,
    }),
  /**
   * Server-side logout — revokes the refresh token. Caller should also
   * clear local auth state via `useAppStore.getState().clearAuth()`.
   * Network failure is silent (logout proceeds locally either way).
   */
  logout: async (refreshToken: string) => {
    try {
      await post<void>("/auth/logout", { refresh_token: refreshToken });
    } catch {
      /* swallow — local clear still runs */
    }
  },
};

// ── Staff auth ───────────────────────────────────────────────────────────────
//
// All staff roles (doctor / admin / pharmacist / nurse) sign in through a
// single email-style endpoint. The backend response includes a `doctor_id`
// when the role is `doctor`, so the doctor portal can resolve "my queue"
// without a follow-up DB lookup.

export interface StaffLoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  role: "admin" | "doctor" | "pharmacist" | "nurse" | "employee" | "hr_manager" | "payroll_admin";
  display_name: string;
  username: string;
  doctor_id: string | null;
}

export const staffAuthApi = {
  login: (username: string, password: string) =>
    post<StaffLoginResponse>("/auth/staff/login", { username, password }),

  /**
   * Staff member rotates their own password from the in-portal /staff/profile
   * page. Same payload shape as the patient flow; routes through a
   * separate URL so audit + structlog entries differentiate the two.
   */
  changePassword: (oldPassword: string, newPassword: string) =>
    post<{ message: string }>("/auth/staff/change-password", {
      old_password: oldPassword,
      new_password: newPassword,
    }),
};

export const doctorPortalApi = {
  /**
   * Today's queue for the signed-in doctor. Optional `date` lets the
   * weekly schedule view show any other day.
   */
  myQueue: (target?: string) =>
    get<AppointmentSummary[]>(`/doctors/me/queue${target ? `?date=${target}` : ""}`),
};

// ── Employee / HR & Workforce ERP (HR programme) ──────────────────────────────
//
// S1 lands the Employee Master + ESS read surface. Statutory IDs are returned
// masked by the backend (PAN masked, Aadhaar/bank as last-4) — never in full.

export interface EmployeeDashboard {
  display_name: string;
  employee_code: string | null;
  licenses_total: number;
  licenses_expiring: number;
  modules: { key: string; status: "live" | "planned" }[];
}

export interface EmployeeLicenseInfo {
  id: string;
  license_type: string;
  license_number: string | null;
  issuing_authority: string | null;
  issued_on: string | null;
  expires_on: string | null;
  status: string;
  days_to_expiry: number | null;
}

export interface MyProfile {
  id: string;
  employee_code: string;
  full_name: string;
  employment_type: string;
  status: string;
  hospital_name_en: string;
  department_name_en: string | null;
  designation_name_en: string | null;
  date_of_joining: string | null;
  blood_group: string | null;
  personal_email: string | null;
  personal_phone: string | null;
  licenses: EmployeeLicenseInfo[];
}

// ── Attendance & Leave shared shapes (HR programme S2) ────────────────────────
export interface AttendanceRecordInfo {
  id: string;
  employee_id: string;
  date: string;
  check_in: string | null;
  check_out: string | null;
  status: string;
  source: string;
  worked_minutes: number | null;
  is_regularized: boolean;
}

export interface AttendanceSummary {
  present: number;
  absent: number;
  late: number;
  on_leave: number;
  week_off: number;
  holiday: number;
  half_day: number;
  total: number;
  records: AttendanceRecordInfo[];
}

export interface ShiftAssignmentInfo {
  id: string;
  date: string;
  shift_id: string;
  shift_name_en: string;
  start_time: string | null;
  end_time: string | null;
  employee_id: string;
}

export interface LeaveBalanceInfo {
  leave_type_id: string;
  code: string;
  name_en: string;
  year: number;
  allocated: number;
  used: number;
  balance: number;
}

export interface LeaveRequestInfo {
  id: string;
  employee_id: string;
  employee_name: string | null;
  leave_type_id: string;
  leave_code: string;
  leave_name_en: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string | null;
  status: string;
  decided_at: string | null;
  decision_note: string | null;
}

export interface LeaveApplyPayload {
  leave_type_id: string;
  start_date: string;
  end_date: string;
  reason?: string;
  half_day?: boolean;
}

export const employeeApi = {
  /** ESS landing summary. Degrades gracefully if no employee is linked. */
  dashboard: () => get<EmployeeDashboard>("/employee/me/dashboard"),
  /** The signed-in employee's read-only profile. 404 if not linked yet. */
  profile: () => get<MyProfile>("/employee/me/profile"),
  // ── S2 ──
  myAttendance: (params: { from?: string; to?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.from) qs.set("from", params.from);
    if (params.to) qs.set("to", params.to);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<AttendanceSummary>(`/employee/me/attendance${s}`);
  },
  myRoster: (params: { from?: string; to?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.from) qs.set("from", params.from);
    if (params.to) qs.set("to", params.to);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<ShiftAssignmentInfo[]>(`/employee/me/roster${s}`);
  },
  form16: (year: number) => get<Form16Info>(`/employee/me/form16?year=${year}`),
  form16PartB: (year: number) => getText(`/employee/me/form16/partb?year=${year}`),
  leaveBalances: () => get<LeaveBalanceInfo[]>("/employee/me/leave/balances"),
  leaveRequests: () => get<LeaveRequestInfo[]>("/employee/me/leave/requests"),
  applyLeave: (body: LeaveApplyPayload) =>
    post<LeaveRequestInfo>("/employee/me/leave/requests", body),
  cancelLeave: (id: string) =>
    post<LeaveRequestInfo>(`/employee/me/leave/requests/${id}/cancel`),
  // ── S3: payslips ──
  payslips: () => get<PayslipSummary[]>("/employee/me/payslips"),
  payslip: (id: string) => get<PayslipDetail>(`/employee/me/payslips/${id}`),
  // ── P3.S1: credentialing & privileges (read-only ESS) ──
  myCredentialing: () => get<CredentialingInfo | null>("/employee/me/credentialing"),
  myPrivileges: () => get<PrivilegeGrantInfo[]>("/employee/me/privileges"),
  // ── P3.S3: on-call & CME (read-only ESS) ──
  myOnCall: (params: { from?: string; to?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.from) qs.set("from", params.from);
    if (params.to) qs.set("to", params.to);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<OnCallInfo[]>(`/employee/me/oncall${s}`);
  },
  myCme: () => get<CmeSummary>("/employee/me/cme"),
  // ── P3.S5: in-app notifications (JWT-resolved — no userId in the path) ──
  notifications: () => get<NotificationListResponse>("/employee/me/notifications"),
  markNotificationRead: (id: string) =>
    post<{ ok: boolean }>(`/employee/me/notifications/${id}/read`),
  markAllNotificationsRead: () =>
    post<{ updated: number }>("/employee/me/notifications/read-all"),
};

// ── Payroll (payroll_admin / finance / admin) — HR programme S3 ────────────────
export interface PayslipLine {
  code: string;
  name_en: string;
  name_hi: string | null;
  amount_paise: number;
}

export interface PayslipSummary {
  id: string;
  payroll_run_id: string;
  employee_id: string;
  employee_name: string;
  period_month: number;
  period_year: number;
  gross_paise: number;
  deductions_paise: number;
  net_paise: number;
  paid_days: number;
  lop_days: number;
}

export interface PayslipDetail extends PayslipSummary {
  total_calendar_days: number;
  earnings: PayslipLine[];
  deductions: PayslipLine[];
}

export interface PayrollRunInfo {
  id: string;
  hospital_id: string | null;
  period_month: number;
  period_year: number;
  status: string;
  run_date: string | null;
  gross_total_paise: number;
  deductions_total_paise: number;
  net_total_paise: number;
  employee_count: number;
}

// ── Statutory (HR programme S4) ───────────────────────────────────────────────
export interface StatutoryLine {
  code: string;
  name_en: string;
  employee_paise: number;
  employer_paise: number;
}

export interface StatutorySummary {
  run_id: string;
  period_month: number;
  period_year: number;
  employee_count: number;
  items: StatutoryLine[];
}

export interface StatutoryConfigInfo {
  id: string;
  statute: string;
  state: string | null;
  label: string;
  params: Record<string, unknown>;
  effective_from: string;
  is_active: boolean;
}

export interface Form16Info {
  employee_id: string;
  employee_name: string;
  pan_masked: string | null;
  financial_year: string;
  tax_regime: string;
  months: number;
  gross_paise: number;
  deductions_paise: number;
  pf_paise: number;
  tds_paise: number;
  net_paise: number;
}

export interface Form24QDeductee {
  employee_id: string;
  employee_name: string;
  tds_paise: number;
}

export interface Form24QInfo {
  financial_year: string;
  quarter: number;
  total_tds_paise: number;
  deductees: Form24QDeductee[];
}

export const payrollApi = {
  listRuns: () => get<PayrollRunInfo[]>("/hr/payroll/runs"),
  runPayroll: (period_month: number, period_year: number, hospital_id?: string) =>
    post<PayrollRunInfo>("/hr/payroll/runs", { period_month, period_year, hospital_id }),
  finaliseRun: (id: string) => post<PayrollRunInfo>(`/hr/payroll/runs/${id}/finalise`),
  runPayslips: (id: string) => get<PayslipSummary[]>(`/hr/payroll/runs/${id}/payslips`),
  payslip: (id: string) => get<PayslipDetail>(`/hr/payroll/payslips/${id}`),
  // ── S4: statutory ──
  statutorySummary: (id: string) => get<StatutorySummary>(`/hr/payroll/runs/${id}/statutory`),
  statutoryConfig: () => get<StatutoryConfigInfo[]>("/hr/payroll/statutory-config"),
  form16: (employeeId: string, year: number) =>
    get<Form16Info>(`/hr/payroll/form16/${employeeId}?year=${year}`),
  form24q: (year: number, quarter: number) =>
    get<Form24QInfo>(`/hr/payroll/24q?year=${year}&quarter=${quarter}`),
  // ── S4.2: statutory file exports (plain text / CSV downloads) ──
  ecrText: (id: string) => getText(`/hr/payroll/runs/${id}/ecr`),
  esicCsv: (id: string) => getText(`/hr/payroll/runs/${id}/esic`),
  tds24qCsv: (year: number, quarter: number) =>
    getText(`/hr/payroll/24q/export?year=${year}&quarter=${quarter}`),
  form16PartB: (employeeId: string, year: number) =>
    getText(`/hr/payroll/form16/${employeeId}/partb?year=${year}`),
};

// ── HR admin (hr_manager / admin) ─────────────────────────────────────────────
export interface DepartmentSummary {
  id: string;
  hospital_id: string;
  name_en: string;
  name_hi: string | null;
  code: string | null;
  is_active: boolean;
}

export interface DesignationSummary {
  id: string;
  name_en: string;
  name_hi: string | null;
  grade: string | null;
  is_active: boolean;
}

export interface EmployeeSummary {
  id: string;
  employee_code: string;
  full_name: string;
  employment_type: string;
  status: string;
  is_active: boolean;
  hospital_id: string;
  hospital_name_en: string;
  department_id: string | null;
  department_name_en: string | null;
  designation_id: string | null;
  designation_name_en: string | null;
  date_of_joining: string | null;
}

export interface EmployeeDetail extends EmployeeSummary {
  user_id: string | null;
  doctor_id: string | null;
  date_of_birth: string | null;
  gender: string | null;
  blood_group: string | null;
  personal_email: string | null;
  personal_phone: string | null;
  emergency_contact: Record<string, unknown> | null;
  reporting_manager_id: string | null;
  reporting_manager_name: string | null;
  date_of_exit: string | null;
  qualifications: string[];
  uan: string | null;
  esic_number: string | null;
  pan_masked: string | null;
  aadhaar_masked: string | null;
  bank_account_masked: string | null;
  bank_ifsc: string | null;
  bank_name: string | null;
  immunizations: string[];
  last_health_check: string | null;
  documents: { id: string; doc_type: string; title: string; file_url: string | null; is_verified: boolean }[];
  licenses: EmployeeLicenseInfo[];
}

export interface EmployeeListResponse {
  items: EmployeeSummary[];
  total: number;
  page: number;
  size: number;
}

export interface EmployeeCreatePayload {
  full_name: string;
  hospital_id: string;
  employment_type: string;
  status?: string;
  department_id?: string | null;
  designation_id?: string | null;
  date_of_joining?: string | null;
  date_of_birth?: string | null;
  gender?: string | null;
  blood_group?: string | null;
  personal_email?: string | null;
  personal_phone?: string | null;
}

export const hrApi = {
  listEmployees: (params: {
    hospital_id?: string;
    department_id?: string;
    status?: string;
    q?: string;
    page?: number;
    size?: number;
  } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return get<EmployeeListResponse>(`/hr/employees${suffix}`);
  },
  getEmployee: (id: string) => get<EmployeeDetail>(`/hr/employees/${id}`),
  createEmployee: (body: EmployeeCreatePayload) => post<EmployeeDetail>("/hr/employees", body),
  updateEmployee: (id: string, body: Partial<EmployeeDetail>) =>
    patch<EmployeeDetail>(`/hr/employees/${id}`, body),
  listDepartments: (hospitalId?: string) =>
    get<DepartmentSummary[]>(`/hr/departments${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  listDesignations: () => get<DesignationSummary[]>("/hr/designations"),
  // ── S2: leave approval queue ──
  leaveQueue: (status = "pending") =>
    get<LeaveRequestInfo[]>(`/hr/leave/requests?status=${encodeURIComponent(status)}`),
  decideLeave: (id: string, action: "approve" | "reject", note?: string) =>
    post<LeaveRequestInfo>(`/hr/leave/requests/${id}/decision`, { action, note }),
};

// ── Credentialing & Privileging (hr_manager / admin) — HR programme P3.S1 ──────
export interface PrivilegeSummary {
  id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  category: string;
  description: string | null;
  department_id: string | null;
  specialty_id: string | null;
  is_active: boolean;
}

export interface CredentialingInfo {
  id: string;
  employee_id: string;
  employee_name: string | null;
  employee_code: string | null;
  status: string;
  verified_qualifications: string[];
  primary_source_verified: boolean;
  notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  valid_until: string | null;
  days_to_expiry: number | null;
}

export interface PrivilegeGrantInfo {
  id: string;
  employee_id: string;
  employee_name: string | null;
  privilege_id: string;
  privilege_code: string | null;
  privilege_name_en: string | null;
  category: string | null;
  status: string;
  scope: Record<string, unknown> | null;
  requested_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  granted_on: string | null;
  expires_on: string | null;
  notes: string | null;
  days_to_expiry: number | null;
}

export const credentialingApi = {
  listPrivileges: (params: { category?: string; department_id?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.category) qs.set("category", params.category);
    if (params.department_id) qs.set("department_id", params.department_id);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<PrivilegeSummary[]>(`/hr/credentialing/privileges${s}`);
  },
  createPrivilege: (body: {
    code: string;
    name_en: string;
    name_hi?: string | null;
    category: string;
    description?: string | null;
    department_id?: string | null;
  }) => post<PrivilegeSummary>("/hr/credentialing/privileges", body),
  // ── Credentialing dossiers ──
  listRecords: (params: { employee_id?: string; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.employee_id) qs.set("employee_id", params.employee_id);
    if (params.status) qs.set("status", params.status);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<CredentialingInfo[]>(`/hr/credentialing/records${s}`);
  },
  openRecord: (body: {
    employee_id: string;
    verified_qualifications?: string[];
    notes?: string | null;
  }) => post<CredentialingInfo>("/hr/credentialing/records", body),
  decideRecord: (
    id: string,
    body: { action: "verify" | "reject"; primary_source_verified?: boolean; valid_for_months?: number; notes?: string },
  ) => post<CredentialingInfo>(`/hr/credentialing/records/${id}/decision`, body),
  // ── Privilege grants (HITL) ──
  listGrants: (params: { employee_id?: string; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.employee_id) qs.set("employee_id", params.employee_id);
    if (params.status) qs.set("status", params.status);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<PrivilegeGrantInfo[]>(`/hr/credentialing/grants${s}`);
  },
  requestGrant: (body: {
    employee_id: string;
    privilege_id: string;
    scope?: Record<string, unknown> | null;
    notes?: string | null;
  }) => post<PrivilegeGrantInfo>("/hr/credentialing/grants", body),
  decideGrant: (
    id: string,
    body: { action: "grant" | "deny" | "revoke"; valid_for_months?: number; notes?: string },
  ) => post<PrivilegeGrantInfo>(`/hr/credentialing/grants/${id}/decision`, body),
};

// ── Clinical rostering & skill-mix safety (hr_manager / admin) — P3.S2 ─────────
export interface StaffingRequirementInfo {
  id: string;
  department_id: string;
  department_name_en: string | null;
  shift_id: string;
  shift_name_en: string | null;
  min_total: number;
  min_nurses: number;
  min_doctors: number;
  required_privilege_id: string | null;
  required_privilege_name_en: string | null;
  notes: string | null;
  is_active: boolean;
}

export interface RosterEntry {
  assignment_id: string;
  employee_id: string;
  employee_name: string;
  is_nurse: boolean;
  is_doctor: boolean;
}

export interface ShiftSafety {
  shift_id: string;
  shift_name_en: string;
  start_time: string | null;
  end_time: string | null;
  assigned_total: number;
  assigned_nurses: number;
  assigned_doctors: number;
  min_total: number;
  min_nurses: number;
  min_doctors: number;
  required_privilege_id: string | null;
  required_privilege_name_en: string | null;
  required_privilege_covered: boolean | null;
  status: "safe" | "understaffed" | "unsafe" | "unconfigured";
  issues: string[];
  entries: RosterEntry[];
}

export interface WardSafetyReport {
  department_id: string;
  department_name_en: string | null;
  date: string;
  safe: boolean;
  shifts: ShiftSafety[];
}

export const rosteringApi = {
  listRequirements: (departmentId?: string) =>
    get<StaffingRequirementInfo[]>(
      `/hr/rostering/requirements${departmentId ? `?department_id=${departmentId}` : ""}`,
    ),
  upsertRequirement: (body: {
    department_id: string;
    shift_id: string;
    min_total?: number;
    min_nurses?: number;
    min_doctors?: number;
    required_privilege_id?: string | null;
    notes?: string | null;
  }) => post<StaffingRequirementInfo>("/hr/rostering/requirements", body),
  assign: (body: {
    employee_id: string;
    shift_id: string;
    department_id: string;
    date: string;
    notes?: string | null;
  }) => post<ShiftAssignmentInfo>("/hr/rostering/assign", body),
  safety: (departmentId: string, date: string) =>
    get<WardSafetyReport>(`/hr/rostering/safety?department_id=${departmentId}&date=${date}`),
};

// ── On-call duty & CME/CPD (hr_manager / admin) — HR programme P3.S3 ───────────
export interface OnCallInfo {
  id: string;
  department_id: string;
  department_name_en: string | null;
  employee_id: string;
  employee_name: string | null;
  date: string;
  role: string;
  contact_phone: string | null;
  notes: string | null;
}

export interface CmeInfo {
  id: string;
  employee_id: string;
  employee_name: string | null;
  title: string;
  provider: string | null;
  category: string;
  credits: number;
  activity_date: string;
  license_type: string | null;
  certificate_url: string | null;
  is_verified: boolean;
}

export interface CmeSummary {
  employee_id: string;
  employee_name: string | null;
  window_from: string;
  window_to: string;
  total_credits: number;
  required_credits: number;
  eligible: boolean;
  shortfall: number;
  records: CmeInfo[];
}

export const dutyApi = {
  // ── On-call rota ──
  listOnCall: (params: { department_id?: string; date?: string; from?: string; to?: string } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v) qs.set(k, v); });
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<OnCallInfo[]>(`/hr/oncall${s}`);
  },
  assignOnCall: (body: {
    department_id: string;
    employee_id: string;
    date: string;
    role?: string;
    contact_phone?: string | null;
    notes?: string | null;
  }) => post<OnCallInfo>("/hr/oncall", body),
  // ── CME / CPD ──
  listCme: (employeeId?: string) =>
    get<CmeInfo[]>(`/hr/cme${employeeId ? `?employee_id=${employeeId}` : ""}`),
  logCme: (body: {
    employee_id: string;
    title: string;
    provider?: string | null;
    category?: string;
    credits?: number;
    activity_date: string;
    license_type?: string | null;
  }) => post<CmeInfo>("/hr/cme", body),
  cmeSummary: (employeeId: string) => get<CmeSummary>(`/hr/cme/summary/${employeeId}`),
};

// ── Locum / contract clinician management (hr_manager / admin) — P3.S4 ─────────
export interface LocumSessionInfo {
  id: string;
  engagement_id: string;
  date: string;
  units: number;
  amount_paise: number;
  notes: string | null;
  is_paid: boolean;
}

export interface LocumEngagementInfo {
  id: string;
  employee_id: string;
  employee_name: string | null;
  department_id: string | null;
  department_name_en: string | null;
  agency: string | null;
  start_date: string;
  end_date: string | null;
  rate_basis: string;
  rate_paise: number;
  status: string;
  notes: string | null;
  activated_at: string | null;
  credentialed: boolean;
  sessions_count: number;
  total_payable_paise: number;
  unpaid_paise: number;
}

export interface LocumEngagementDetail extends LocumEngagementInfo {
  sessions: LocumSessionInfo[];
}

export const locumApi = {
  listEngagements: (params: { status?: string; department_id?: string; employee_id?: string } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v) qs.set(k, v); });
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<LocumEngagementInfo[]>(`/hr/locum/engagements${s}`);
  },
  createEngagement: (body: {
    employee_id: string;
    department_id?: string | null;
    agency?: string | null;
    start_date: string;
    end_date?: string | null;
    rate_basis?: string;
    rate_paise?: number;
    notes?: string | null;
  }) => post<LocumEngagementInfo>("/hr/locum/engagements", body),
  getEngagement: (id: string) => get<LocumEngagementDetail>(`/hr/locum/engagements/${id}`),
  decide: (id: string, action: "activate" | "complete" | "cancel", notes?: string) =>
    post<LocumEngagementInfo>(`/hr/locum/engagements/${id}/decision`, { action, notes }),
  logSession: (id: string, body: { date: string; units: number; notes?: string | null }) =>
    post<LocumSessionInfo>(`/hr/locum/engagements/${id}/sessions`, body),
  paySession: (sessionId: string) => post<LocumSessionInfo>(`/hr/locum/sessions/${sessionId}/pay`),
};

// ── NABH HRM evidence pack (hr_manager / admin) — A3 (moat capstone) ──
//
// Read-only compliance reads. Each element carries a stable `code` + `status`
// + a `metrics` bag; all display labels live in `t.nabh.*` (i18n parity), so
// the backend never serialises a user-facing string.

/** One NABH HRM objective element evaluated for an employee. */
export interface EvidenceElement {
  code: string;                       // e.g. "HRM.CRED" — mapped to a label via t.nabh.elements
  status: "compliant" | "attention" | "gap" | "not_applicable";
  applicable: boolean;
  metrics: Record<string, unknown>;   // element-specific numbers/booleans
}

export interface EmployeeEvidencePack {
  employee_id: string;
  employee_code: string;
  employee_name: string;
  department: string | null;
  designation: string | null;
  hospital: string | null;
  is_clinical: boolean;
  generated_at: string;
  elements: EvidenceElement[];
  score: number;
  applicable_count: number;
  compliant_count: number;
  attention_count: number;
  gap_count: number;
  readiness: "ready" | "minor_gaps" | "action_required";
}

export interface FacilityElementStat {
  code: string;
  applies_to: "all" | "clinical";
  compliant: number;
  attention: number;
  gap: number;
  applicable: number;
  not_applicable: number;
}

export interface StaffGap {
  employee_id: string;
  employee_code: string;
  employee_name: string;
  gap_codes: string[];
  gap_count: number;
}

export interface FacilitySummary {
  generated_at: string;
  hospital_id: string | null;
  department_id: string | null;
  total_staff: number;
  clinical_staff: number;
  readiness_score: number;
  staff_with_gaps: number;
  elements: FacilityElementStat[];
  gaps: StaffGap[];
}

export const nabhApi = {
  summary: (params: { hospital_id?: string; department_id?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params.department_id) qs.set("department_id", params.department_id);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<FacilitySummary>(`/hr/nabh/summary${s}`);
  },
  evidence: (employeeId: string) => get<EmployeeEvidencePack>(`/hr/nabh/evidence/${employeeId}`),
};

// ── Recruitment / ATS (hr_manager / admin) — first AI feature ──────────────────
//
// AI resume parsing under a human-in-the-loop gate: `parse` stages the LLM
// output as `ai_draft` (status "pending"); it is only copied into the trusted
// `parsed_data` once a reviewer accepts it (root rule #2 — never auto-save AI).

/** Structured fields the resume parser produces (draft and accepted share this). */
export interface ParsedResume {
  full_name?: string | null;
  email?: string | null;
  phone?: string | null;
  current_title?: string | null;
  experience_years?: number | null;
  skills?: string[];
  qualifications?: string[];
  summary?: string | null;
}

export interface RequisitionInfo {
  id: string;
  hospital_id: string;
  department_id: string | null;
  designation_id: string | null;
  title: string;
  description: string | null;
  employment_type: string | null;
  openings: number;
  status: string;
  candidate_count: number | null;
}

export interface CandidateInfo {
  id: string;
  requisition_id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  source: string | null;
  resume_text: string | null;
  status: string;
  ai_draft: ParsedResume | null;
  ai_draft_status: "none" | "pending" | "accepted" | "rejected";
  parsed_data: ParsedResume | null;
  parsed_at: string | null;
  reviewed_at: string | null;
}

export const recruitmentApi = {
  listRequisitions: (params: { status?: string; hospital_id?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.status) qs.set("status", params.status);
    if (params.hospital_id) qs.set("hospital_id", params.hospital_id);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<RequisitionInfo[]>(`/hr/recruitment/requisitions${s}`);
  },
  createRequisition: (body: {
    hospital_id: string;
    title: string;
    department_id?: string | null;
    designation_id?: string | null;
    description?: string | null;
    employment_type?: string | null;
    openings?: number;
  }) => post<RequisitionInfo>("/hr/recruitment/requisitions", body),
  listCandidates: (params: { requisition_id?: string; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.requisition_id) qs.set("requisition_id", params.requisition_id);
    if (params.status) qs.set("status", params.status);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<CandidateInfo[]>(`/hr/recruitment/candidates${s}`);
  },
  createCandidate: (body: {
    requisition_id: string;
    full_name: string;
    email?: string | null;
    phone?: string | null;
    source?: string | null;
    resume_text?: string | null;
  }) => post<CandidateInfo>("/hr/recruitment/candidates", body),
  parseResume: (id: string) => post<CandidateInfo>(`/hr/recruitment/candidates/${id}/parse`, {}),
  decideParse: (id: string, action: "accept" | "reject") =>
    post<CandidateInfo>(`/hr/recruitment/candidates/${id}/parse/decision`, { action }),
  setStatus: (id: string, status: string) =>
    post<CandidateInfo>(`/hr/recruitment/candidates/${id}/status`, { status }),
};

// ── HR Copilot (hr_manager / admin) — advisory, read-only AI assistant ─────────
//
// Answers HR questions grounded in a live workforce snapshot. Read-only: it
// never mutates data (so no HITL gate is needed — rule #2 governs AI mutations).

export interface CopilotContext {
  headcount: { total_active: number; clinical: number; non_clinical: number };
  licences: {
    expiring_soon: number;
    expired: number;
    examples: { employee: string | null; license_type: string; expires_on: string; days_left: number }[];
  };
  credentialing: { pending_review: number };
  nabh_hrm: { readiness_score: number; staff_with_gaps: number };
  recruitment: { open_requisitions: number; active_candidates: number };
  leave: { pending_requests: number };
}

export interface CopilotTurn {
  role: "user" | "assistant";
  content: string;
}

export interface CopilotResponse {
  answer: string;
  context: CopilotContext;
}

export const copilotApi = {
  context: (hospitalId?: string) =>
    get<CopilotContext>(`/hr/copilot/context${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  ask: (body: { question: string; history?: CopilotTurn[]; language?: string; hospital_id?: string }) =>
    post<CopilotResponse>("/hr/copilot/ask", body),
};

// ── AI Analytics platform (leadership chat) — get_current_analytics_user ───────

/** One executed, output-filtered result set — the chart layer's input. */
export interface AnalyticsResultSet {
  domain: string;
  label_en: string;
  label_hi: string;
  metric_key: string | null;
  metric_label_en: string | null;
  metric_label_hi: string | null;
  unit: string;
  columns: string[];
  rows: Record<string, unknown>[];
}

/** Grounded answer + provenance from `POST /api/analytics/ask`. */
export interface AnalyticsAnswer {
  answer: string;
  decision: "answered" | "blocked" | "no_data";
  route: string | null;
  intent: string | null;
  blocked_reason: string | null;
  plan: string[];
  domains: string[];
  generated_sql: Record<string, string>;
  tables_touched: string[];
  row_count: number | null;
  metrics_used: string[];
  certified: boolean;
  /** Result sets for dynamic visualisation (already output-filtered). */
  results: AnalyticsResultSet[];
  /** On no_data: certified capabilities the consulted domains CAN answer. */
  suggestions: string[];
}

/** A certified metric definition ("how was this calculated?"). */
export interface MetricDefinition {
  key: string;
  domain: string;
  label_en: string;
  label_hi: string;
  description: string;
  unit: string;
  grain: string[];
  tables: string[];
  sql: string;
  owner: string;
  approved_by: string;
  version: number;
  status: string;
}

/** One row of the analytics audit trail. */
export interface AnalyticsAuditEntry {
  id: string;
  timestamp: string | null;
  role: string | null;
  language: string | null;
  question: string;
  route: string | null;
  intent: string | null;
  decision: string;
  blocked_reason: string | null;
  domains: string[];
  generated_sql: Record<string, string>;
  tables_touched: string[];
  row_count: number | null;
  result_hash: string | null;
  metrics_used: string[];
  certified: boolean | null;
  provider: string | null;
  model: string | null;
  latency_ms: number | null;
}

/** Model-config seam + fail-closed guard status. */
export interface AnalyticsHealth {
  provider: string;
  model: string;
  geography: string;
  region: string | null;
  allowed_for_real_data: boolean;
  synthetic_database: boolean;
  inference_allowed: boolean;
}

export const analyticsApi = {
  health: () => get<AnalyticsHealth>("/analytics/health"),
  ask: (body: { question: string; language?: string }) =>
    post<AnalyticsAnswer>("/analytics/ask", body),
  metrics: (domain?: string) =>
    get<MetricDefinition[]>(`/analytics/metrics${domain ? `?domain=${domain}` : ""}`),
  audit: (limit = 20) => get<AnalyticsAuditEntry[]>(`/analytics/audit?limit=${limit}`),
};

// ── Payroll anomaly detection (payroll_admin / finance / admin) — AI + HITL ────
//
// A scan flags suspicious payslips; each finding is reviewed (acknowledge /
// dismiss) before it is treated as actionable — the HITL gate. Findings carry
// numeric `detail`; the frontend localises the explanation (i18n parity).

export interface PayrollAnomalyInfo {
  id: string;
  payroll_run_id: string;
  payslip_id: string | null;
  employee_id: string;
  employee_name: string;
  anomaly_type: "net_pay_swing" | "net_pay_outlier" | "negative_net" | "missing_deductions" | "high_deduction_ratio";
  severity: "low" | "medium" | "high";
  score: number;
  detail: Record<string, number | string>;
  status: "flagged" | "acknowledged" | "dismissed";
  reviewed_at: string | null;
}

export interface AnomalyScanResult {
  run_id: string;
  period: string;
  scanned_payslips: number;
  flagged: number;
  severity_counts: Record<string, number>;
  summary: string;
  anomalies: PayrollAnomalyInfo[];
}

export const payrollAnomalyApi = {
  scan: (runId: string, language?: string) =>
    post<AnomalyScanResult>(`/hr/payroll/runs/${runId}/anomalies/scan`, { language: language ?? "en" }),
  list: (runId: string, status?: string) =>
    get<PayrollAnomalyInfo[]>(`/hr/payroll/runs/${runId}/anomalies${status ? `?status=${status}` : ""}`),
  decide: (anomalyId: string, action: "acknowledge" | "dismiss") =>
    post<PayrollAnomalyInfo>(`/hr/payroll/anomalies/${anomalyId}/decision`, { action }),
};

// ── Performance / PMS (Phase 2 — appraisals, HITL AI summary) ──────────────────

export interface CycleInfo {
  id: string;
  name: string;
  period_label: string | null;
  status: string;
  starts_on: string | null;
  ends_on: string | null;
  appraisal_count: number | null;
}

export interface GoalInfo {
  id: string;
  title: string;
  description: string | null;
  weight: number;
  self_rating: number | null;
  manager_rating: number | null;
  comments: string | null;
}

export interface AppraisalInfo {
  id: string;
  cycle_id: string;
  employee_id: string;
  employee_name: string;
  manager_id: string | null;
  status: "self_review" | "manager_review" | "completed";
  self_rating: number | null;
  self_comments: string | null;
  self_submitted_at: string | null;
  manager_rating: number | null;
  manager_comments: string | null;
  overall_rating: number | null;
  finalized_at: string | null;
  ai_summary_draft: string | null;
  ai_summary_status: "none" | "pending" | "accepted" | "rejected";
  goals: GoalInfo[];
}

interface GoalRatingBody { goal_id: string; rating: number; comments?: string | null }

export const performanceApi = {
  // HR / manager
  listCycles: () => get<CycleInfo[]>("/hr/performance/cycles"),
  createCycle: (body: { name: string; period_label?: string | null }) =>
    post<CycleInfo>("/hr/performance/cycles", body),
  listAppraisals: (params: { cycle_id?: string; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.cycle_id) qs.set("cycle_id", params.cycle_id);
    if (params.status) qs.set("status", params.status);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<AppraisalInfo[]>(`/hr/performance/appraisals${s}`);
  },
  getAppraisal: (id: string) => get<AppraisalInfo>(`/hr/performance/appraisals/${id}`),
  openAppraisal: (body: {
    cycle_id: string;
    employee_id: string;
    goals?: { title: string; description?: string | null; weight?: number }[];
  }) => post<AppraisalInfo>("/hr/performance/appraisals", body),
  generateSummary: (id: string, language?: string) =>
    post<AppraisalInfo>(`/hr/performance/appraisals/${id}/summary`, { language: language ?? "en" }),
  decideSummary: (id: string, action: "accept" | "reject") =>
    post<AppraisalInfo>(`/hr/performance/appraisals/${id}/summary/decision`, { action }),
  managerReview: (id: string, body: {
    manager_rating?: number | null;
    manager_comments?: string | null;
    goals?: GoalRatingBody[];
  }) => post<AppraisalInfo>(`/hr/performance/appraisals/${id}/manager-review`, body),
  // ESS (self review)
  myAppraisals: () => get<AppraisalInfo[]>("/employee/me/appraisals"),
  submitSelfReview: (id: string, body: {
    self_rating?: number | null;
    self_comments?: string | null;
    goals?: GoalRatingBody[];
  }) => post<AppraisalInfo>(`/employee/me/appraisals/${id}/self-review`, body),
};

// ── Training / L&D (Phase 2 — catalogue, sessions, records) ────────────────────

export interface CourseInfo {
  id: string;
  title: string;
  category: string;
  description: string | null;
  is_mandatory: boolean;
  validity_days: number | null;
  is_active: boolean;
}

export interface TrainingSessionInfo {
  id: string;
  course_id: string;
  course_title: string | null;
  scheduled_on: string | null;
  faculty: string | null;
  venue: string | null;
  capacity: number | null;
  status: string;
}

export interface TrainingRecordInfo {
  id: string;
  employee_id: string;
  employee_name: string;
  course_id: string;
  session_id: string | null;
  course_title: string;
  is_mandatory: boolean;
  status: "nominated" | "completed" | "cancelled";
  completed_on: string | null;
  expires_on: string | null;
  expired: boolean;
  score: number | null;
}

export const trainingApi = {
  // HR
  listCourses: () => get<CourseInfo[]>("/hr/training/courses"),
  createCourse: (body: {
    title: string; category: string; description?: string | null;
    is_mandatory?: boolean; validity_days?: number | null;
  }) => post<CourseInfo>("/hr/training/courses", body),
  listSessions: () => get<TrainingSessionInfo[]>("/hr/training/sessions"),
  scheduleSession: (body: {
    course_id: string; scheduled_on?: string | null;
    faculty?: string | null; venue?: string | null; capacity?: number | null;
  }) => post<TrainingSessionInfo>("/hr/training/sessions", body),
  nominate: (body: { session_id: string; employee_ids: string[] }) =>
    post<TrainingRecordInfo[]>("/hr/training/nominate", body),
  listRecords: (params: { session_id?: string; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.session_id) qs.set("session_id", params.session_id);
    if (params.status) qs.set("status", params.status);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<TrainingRecordInfo[]>(`/hr/training/records${s}`);
  },
  complete: (recordId: string, body: { completed_on?: string | null; score?: number | null }) =>
    post<TrainingRecordInfo>(`/hr/training/records/${recordId}/complete`, body),
  // ESS
  myTraining: () => get<TrainingRecordInfo[]>("/employee/me/training"),
};

// ── Onboarding (Phase 2 — cases + checklist, converts to employee) ─────────────

export interface OnboardingTaskInfo {
  id: string;
  case_id: string;
  title: string;
  category: "document" | "form" | "it_setup" | "orientation";
  is_required: boolean;
  assignee: "candidate" | "hr";
  status: "pending" | "submitted" | "verified" | "rejected";
  document_name: string | null;
  review_note: string | null;
  order_index: number;
}

export interface OnboardingProgress {
  required_total: number;
  verified_count: number;
  percent: number;
  ready_to_complete: boolean;
}

export interface OnboardingCaseInfo {
  id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  designation_title: string | null;
  department_id: string | null;
  hospital_id: string;
  join_date: string | null;
  employment_type: string;
  status: "invited" | "in_progress" | "completed" | "withdrawn";
  employee_id: string | null;
  notes: string | null;
  tasks: OnboardingTaskInfo[];
  progress: OnboardingProgress;
}

export const onboardingApi = {
  listCases: (status?: string) =>
    get<OnboardingCaseInfo[]>(`/hr/onboarding/cases${status ? `?status=${status}` : ""}`),
  getCase: (id: string) => get<OnboardingCaseInfo>(`/hr/onboarding/cases/${id}`),
  createCase: (body: {
    full_name: string; email?: string | null; phone?: string | null;
    designation_title?: string | null; hospital_id: string;
    join_date?: string | null; employment_type?: string; seed_checklist?: boolean;
  }) => post<OnboardingCaseInfo>("/hr/onboarding/cases", body),
  setStatus: (id: string, status: string) =>
    patch<OnboardingCaseInfo>(`/hr/onboarding/cases/${id}/status`, { status }),
  complete: (id: string) => post<OnboardingCaseInfo>(`/hr/onboarding/cases/${id}/complete`, {}),
  submitTask: (taskId: string, document_name?: string | null) =>
    post<OnboardingTaskInfo>(`/hr/onboarding/tasks/${taskId}/submit`, { document_name }),
  verifyTask: (taskId: string, action: "verify" | "reject", note?: string | null) =>
    post<OnboardingTaskInfo>(`/hr/onboarding/tasks/${taskId}/verify`, { action, note }),
};

// ── Reimbursements (Phase 2 — expense claims; money is paise) ──────────────────

export interface ReimbursementItemInfo {
  id: string;
  expense_date: string | null;
  description: string;
  amount_paise: number;
  receipt_name: string | null;
}

export interface ReimbursementClaimInfo {
  id: string;
  employee_id: string;
  employee_name: string;
  hospital_id: string | null;
  category: "travel" | "medical" | "food" | "communication" | "training" | "other";
  title: string;
  description: string | null;
  total_paise: number;
  approved_paise: number | null;
  status: "draft" | "submitted" | "approved" | "rejected" | "paid";
  submitted_at: string | null;
  review_note: string | null;
  paid_at: string | null;
  payment_ref: string | null;
  items: ReimbursementItemInfo[];
}

interface ClaimItemInput {
  description: string;
  amount_paise: number;
  expense_date?: string | null;
  receipt_name?: string | null;
}

export const reimbursementApi = {
  // ESS
  myClaims: () => get<ReimbursementClaimInfo[]>("/employee/me/reimbursements"),
  createClaim: (body: {
    title: string; category: string; description?: string | null; items: ClaimItemInput[];
  }) => post<ReimbursementClaimInfo>("/employee/me/reimbursements", body),
  submitClaim: (id: string) =>
    post<ReimbursementClaimInfo>(`/employee/me/reimbursements/${id}/submit`, {}),
  // HR / finance
  listClaims: (status?: string) =>
    get<ReimbursementClaimInfo[]>(`/hr/reimbursements${status ? `?status=${status}` : ""}`),
  getClaim: (id: string) => get<ReimbursementClaimInfo>(`/hr/reimbursements/${id}`),
  approve: (id: string, body: { approved_paise?: number | null; note?: string | null }) =>
    post<ReimbursementClaimInfo>(`/hr/reimbursements/${id}/approve`, body),
  reject: (id: string, note?: string | null) =>
    post<ReimbursementClaimInfo>(`/hr/reimbursements/${id}/reject`, { note }),
  pay: (id: string, payment_ref?: string | null) =>
    post<ReimbursementClaimInfo>(`/hr/reimbursements/${id}/pay`, { payment_ref }),
};

// ── Loans (Phase 2 — salary advances; money is paise) ──────────────────────────

export interface LoanRepaymentInfo {
  id: string;
  installment_no: number;
  due_date: string | null;
  amount_paise: number;
  status: "scheduled" | "paid" | "waived";
  paid_on: string | null;
}

export interface LoanInfo {
  id: string;
  employee_id: string;
  employee_name: string;
  hospital_id: string | null;
  loan_type: "salary_advance" | "personal" | "emergency" | "festival" | "other";
  principal_paise: number;
  interest_rate: number;
  tenure_months: number;
  emi_paise: number;
  total_payable_paise: number;
  outstanding_paise: number;
  reason: string | null;
  status: "requested" | "approved" | "rejected" | "cancelled" | "active" | "closed";
  review_note: string | null;
  disbursed_at: string | null;
  repayments: LoanRepaymentInfo[];
}

export const loanApi = {
  // ESS
  myLoans: () => get<LoanInfo[]>("/employee/me/loans"),
  requestLoan: (body: {
    loan_type: string; principal_paise: number; tenure_months: number; reason?: string | null;
  }) => post<LoanInfo>("/employee/me/loans", body),
  cancelLoan: (id: string) => post<LoanInfo>(`/employee/me/loans/${id}/cancel`, {}),
  // HR / finance
  listLoans: (status?: string) =>
    get<LoanInfo[]>(`/hr/loans${status ? `?status=${status}` : ""}`),
  getLoan: (id: string) => get<LoanInfo>(`/hr/loans/${id}`),
  approve: (id: string, body: { interest_rate?: number | null; tenure_months?: number | null; note?: string | null }) =>
    post<LoanInfo>(`/hr/loans/${id}/approve`, body),
  reject: (id: string, note?: string | null) =>
    post<LoanInfo>(`/hr/loans/${id}/reject`, { note }),
  disburse: (id: string) => post<LoanInfo>(`/hr/loans/${id}/disburse`, {}),
  payInstallment: (repaymentId: string) =>
    post<LoanInfo>(`/hr/loans/repayments/${repaymentId}/pay`, {}),
};

// ── Exit + auto-FnF (Phase 2 capstone — money is paise) ────────────────────────

export interface ClearanceInfo {
  id: string;
  department: string;
  status: "pending" | "cleared" | "blocked";
  note: string | null;
  order_index: number;
}

export interface ExitCaseInfo {
  id: string;
  employee_id: string;
  employee_name: string;
  hospital_id: string | null;
  exit_type: "resignation" | "termination" | "retirement" | "end_of_contract" | "absconding";
  reason: string | null;
  notice_date: string | null;
  last_working_day: string | null;
  status: "initiated" | "clearance" | "settlement" | "completed" | "cancelled";
  settlement_status: "pending" | "computed" | "approved" | "paid";
  final_salary_paise: number;
  leave_encashment_paise: number;
  gratuity_paise: number;
  bonus_paise: number;
  reimbursement_payable_paise: number;
  loan_recovery_paise: number;
  notice_recovery_paise: number;
  other_deduction_paise: number;
  gross_settlement_paise: number;
  net_settlement_paise: number;
  settlement_note: string | null;
  settled_at: string | null;
  clearance_complete: boolean;
  clearance_items: ClearanceInfo[];
}

export const exitApi = {
  listCases: (status?: string) =>
    get<ExitCaseInfo[]>(`/hr/exits${status ? `?status=${status}` : ""}`),
  getCase: (id: string) => get<ExitCaseInfo>(`/hr/exits/${id}`),
  createCase: (body: {
    employee_id: string; exit_type: string; reason?: string | null;
    notice_date?: string | null; last_working_day?: string | null; seed_clearance?: boolean;
  }) => post<ExitCaseInfo>("/hr/exits", body),
  updateClearance: (itemId: string, status: string, note?: string | null) =>
    post<ExitCaseInfo>(`/hr/exits/clearance/${itemId}`, { status, note }),
  computeSettlement: (id: string, body: {
    final_salary_paise: number; leave_encashment_paise: number; gratuity_paise: number;
    bonus_paise: number; notice_recovery_paise: number; other_deduction_paise: number;
    note?: string | null;
  }) => post<ExitCaseInfo>(`/hr/exits/${id}/settlement`, body),
  approveSettlement: (id: string) => post<ExitCaseInfo>(`/hr/exits/${id}/settlement/approve`, {}),
  complete: (id: string) => post<ExitCaseInfo>(`/hr/exits/${id}/complete`, {}),
  cancel: (id: string) => post<ExitCaseInfo>(`/hr/exits/${id}/cancel`, {}),
};

// ── Attrition prediction (Phase 2 — AI-assisted, HITL-gated) ───────────────────

export interface AttritionRiskInfo {
  id: string;
  employee_id: string;
  employee_name: string;
  hospital_id: string | null;
  score: number;
  band: "low" | "medium" | "high";
  factors: string[];
  recommended_action: string | null;
  ai_action_status: "none" | "pending" | "accepted" | "rejected";
  status: "open" | "acknowledged" | "dismissed";
  review_note: string | null;
  last_scan_at: string | null;
}

export interface AttritionScanResult {
  scanned: number;
  flagged: number;
  by_band: Record<string, number>;
  briefing: string;
  risks: AttritionRiskInfo[];
}

export const attritionApi = {
  scan: (hospital_id?: string, language?: string) =>
    post<AttritionScanResult>("/hr/attrition/scan", { hospital_id, language: language ?? "en" }),
  listRisks: (params: { status?: string; band?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.status) qs.set("status", params.status);
    if (params.band) qs.set("band", params.band);
    const s = qs.toString() ? `?${qs.toString()}` : "";
    return get<AttritionRiskInfo[]>(`/hr/attrition/risks${s}`);
  },
  generateAction: (riskId: string, language?: string) =>
    post<AttritionRiskInfo>(`/hr/attrition/risks/${riskId}/action`, { language: language ?? "en" }),
  decide: (riskId: string, decision: "acknowledge" | "dismiss", note?: string | null) =>
    post<AttritionRiskInfo>(`/hr/attrition/risks/${riskId}/decision`, { decision, note }),
};

// ── Hospitals ─────────────────────────────────────────────────────────────────
//
// Same canonical-vs-friendly-name story as doctors: the backend serialises
// `name_en` / `address_en`, the UI was written against `name` / `address`.
// Transform once here so the home page and detail views stay simple.
//
// `image_url` doesn't exist as a backend column yet — we always emit `null`
// and the UI renders a gradient placeholder for that case.

interface BackendHospital {
  id: string;
  name_en: string;
  name_hi: string;
  slug: string;
  city: string;
  address_en: string | null;
  address_hi?: string | null;
  phone: string;
  emergency_phone: string;
  total_beds: number;
  icu_beds: number;
  nabh_accredited: boolean;
  established_year: number | null;
  // Detail-only — present when the source response came from /hospitals/{id}
  lat?: number | string | null;
  lng?: number | string | null;
}

function toHospitalSummary(h: BackendHospital): HospitalSummary {
  return {
    id: h.id,
    name: h.name_en,
    city: h.city,
    // Fall back to the city when we don't have a full address row — keeps
    // the address line on the card from being awkwardly empty.
    address: h.address_en?.trim() || h.city,
    phone: h.phone,
    emergency_phone: h.emergency_phone,
    total_beds: h.total_beds,
    icu_beds: h.icu_beds,
    established_year: h.established_year,
    nabh_accredited: h.nabh_accredited,
    image_url: null,
  };
}

function toHospitalDetail(h: BackendHospital): HospitalDetail {
  return {
    ...toHospitalSummary(h),
    specialties: [],
    lat: h.lat == null ? null : Number(h.lat),
    lng: h.lng == null ? null : Number(h.lng),
  };
}

export const hospitalsApi = {
  list: async () => {
    const raw = await get<BackendHospital[]>("/hospitals");
    return raw.map(toHospitalSummary);
  },
  get: async (id: string) => {
    const raw = await get<BackendHospital>(`/hospitals/${id}`);
    return toHospitalDetail(raw);
  },
};

// ── Specialties ───────────────────────────────────────────────────────────────
//
// Backend stores `icon_name` as a lowercase Lucide identifier (e.g. "heart",
// "brain"). The home-page card renders `{spec.icon}` as a glyph inside a
// `<span role="img">`, so we translate the Lucide name to an emoji here.
// Add new entries to the map as new specialty icons are seeded.

const LUCIDE_ICON_EMOJI: Record<string, string> = {
  heart:          "❤️",
  brain:          "🧠",
  bone:           "🦴",
  activity:       "🩺",
  wind:           "💨",
  droplet:        "💧",
  filter:         "🧬",
  zap:            "⚡",
  users:          "👥",
  baby:           "👶",
  stethoscope:    "🩺",
  "alert-circle": "🚨",
};

interface BackendSpecialty {
  id: string;
  name_en: string;
  name_hi: string;
  slug: string;
  icon_name: string | null;
  description_en?: string | null;
  description_hi?: string | null;
  sort_order: number;
  doctor_count: number;
}

function toSpecialty(s: BackendSpecialty): Specialty {
  return {
    id: s.id,
    name: s.name_en,
    name_hi: s.name_hi,
    icon: (s.icon_name && LUCIDE_ICON_EMOJI[s.icon_name]) || "🩺",
    doctor_count: s.doctor_count,
  };
}

export const specialtiesApi = {
  list: async () => {
    const raw = await get<BackendSpecialty[]>("/specialties");
    return raw.map(toSpecialty);
  },
};

// ── Doctors ───────────────────────────────────────────────────────────────────
//
// The FastAPI doctor schemas use canonical column names (full_name,
// specialty_name_en, consultation_fee_inr…) that don't match the friendlier
// names the UI was written against (name, specialty, consultation_fee…).
// Rather than rename the UI everywhere we transform the response here, so
// the rest of the app keeps using DoctorCard / DoctorDetail unchanged.

interface BackendDoctor {
  id: string;
  full_name: string;
  qualification: string;
  experience_years: number;
  photo_initials: string | null;
  consultation_fee_inr: number | null;
  rating: number | string;
  total_reviews: number;
  /** 5-digit state medical council registration number. Optional for
   *  legacy rows pre-0005; real-world doctors always carry one. */
  registration_number: string | null;
  specialty_name_en: string;
  specialty_name_hi: string;
  hospital_name_en: string;
  hospital_city: string;
  available_days: string[];
  languages: string[];
  bio_en?: string | null;
  bio_hi?: string | null;
}

function toDoctorCard(d: BackendDoctor): DoctorCard {
  return {
    id: d.id,
    name: d.full_name,
    specialty: d.specialty_name_en,
    specialty_hi: d.specialty_name_hi || d.specialty_name_en,
    hospital: d.hospital_name_en,
    city: d.hospital_city,
    experience_years: d.experience_years,
    rating: Number(d.rating),
    review_count: d.total_reviews,
    consultation_fee: d.consultation_fee_inr ?? 0,
    languages: d.languages ?? [],
    available_days: d.available_days ?? [],
    image_url: null,
    registration_number: d.registration_number,
  };
}

function toDoctorDetail(d: BackendDoctor): DoctorDetail {
  return {
    ...toDoctorCard(d),
    // Backend stores qualification as a single string ("MBBS, MD"); split
    // on commas so the UI can render each as its own chip.
    qualifications: (d.qualification || "")
      .split(",")
      .map((q) => q.trim())
      .filter(Boolean),
    bio: d.bio_en ?? "",
    next_available: null,
  };
}

interface BackendSlot {
  id: string;
  doctor_id: string;
  date: string;
  start_time: string;
  end_time: string;
  is_booked: boolean;
}

export interface DoctorPage {
  items: DoctorCard[];
  /** Number of doctors matching the filter across **all** pages. Read from
   *  the ``X-Total-Count`` response header. */
  total: number;
  page: number;
  size: number;
}

/** Sort order accepted by both ``listPage`` and the backend service. */
export type DoctorSort = "name" | "rating" | "experience";

export const doctorsApi = {
  list: async (params?: { specialty?: string; city?: string; search?: string }) => {
    // The backend's `/api/doctors` endpoint accepts `name`, `specialty`,
    // `hospital`, `city`. The frontend UI uses the more natural `search`
    // term for free-text — translate to `name` here so the search box
    // actually drives a `Doctor.full_name ILIKE %x%` filter server-side.
    const wire: Record<string, string> = {};
    if (params?.search?.trim())    wire.name      = params.search.trim();
    if (params?.specialty?.trim()) wire.specialty = params.specialty.trim();
    if (params?.city?.trim())      wire.city      = params.city.trim();

    const qs = new URLSearchParams(wire).toString();
    const raw = await get<BackendDoctor[]>(`/doctors${qs ? `?${qs}` : ""}`);
    return raw.map(toDoctorCard);
  },
  /**
   * Paginated directory fetch. Returns the current page's doctors plus
   * the total filtered count so the caller can render a page navigator.
   * Defaults to alphabetical sort and 10 rows per page to match the
   * public ``/doctors`` directory UX.
   */
  listPage: async (params: {
    page?: number;
    size?: number;
    sort?: DoctorSort;
    specialty?: string;
    city?: string;
    search?: string;
  }): Promise<DoctorPage> => {
    const page = params.page ?? 1;
    const size = params.size ?? 10;
    const sort = params.sort ?? "name";

    const wire: Record<string, string> = {
      page: String(page),
      size: String(size),
      sort,
    };
    if (params.search?.trim())    wire.name      = params.search.trim();
    if (params.specialty?.trim()) wire.specialty = params.specialty.trim();
    if (params.city?.trim())      wire.city      = params.city.trim();

    const qs = new URLSearchParams(wire).toString();
    const { data, res } = await requestWithMeta<BackendDoctor[]>(`/doctors?${qs}`);
    // Header is exposed via ``Access-Control-Expose-Headers`` from the
    // backend; fall back to the page length if the header is missing
    // (e.g. when MSW intercepts the call without setting headers).
    const totalHdr = res.headers.get("X-Total-Count");
    const total = totalHdr ? parseInt(totalHdr, 10) : data.length;
    return { items: data.map(toDoctorCard), total, page, size };
  },
  get: async (id: string) => {
    const raw = await get<BackendDoctor>(`/doctors/${id}`);
    return toDoctorDetail(raw);
  },
  /**
   * Wraps the flat `SlotInfo[]` returned by `/api/doctors/{id}/slots?date=…`
   * into the single-group `SlotGroup[]` shape the slot picker expects, and
   * flips `is_booked` → `is_available` so disabled-state checks read naturally.
   */
  slots: async (id: string, date: string): Promise<SlotGroup[]> => {
    const raw = await get<BackendSlot[]>(`/doctors/${id}/slots?date=${date}`);
    return [{
      date,
      slots: raw.map((s) => ({
        id: s.id,
        start_time: s.start_time,
        end_time: s.end_time,
        is_available: !s.is_booked,
      })),
    }];
  },
};

// ── Appointments ──────────────────────────────────────────────────────────────
export const appointmentsApi = {
  book: (body: BookAppointmentRequest) =>
    post<AppointmentSummary>("/appointments", body),
  list: () => get<AppointmentSummary[]>("/appointments/mine"),
  cancel: (id: string, reason?: string) =>
    patch<AppointmentSummary>(`/appointments/${id}/cancel`, { reason }),
  // M19.9 P2B — OPD token booking (dual-mode scheduling).
  bookOpdToken: (body: OpdBookingRequest) =>
    post<OpdBookingResponse>("/appointments/opd", body),
  // Guest-or-auth Teleconsult slot booking (identity via /identify for guests).
  bookSlotGuest: (body: SlotGuestBookingRequest) =>
    post<AppointmentSummary>("/appointments/slot", body),
  // M19.9 P2D — one-shot live-tracker snapshot (then attach to SSE stream).
  tracker: (id: string) => get<TrackerSnapshot>(`/appointments/${id}/tracker`),
  // M19.9-FIX6 — verify a phone via OTP + fetch its patient roster.
  identify: (phone: string, otp: string) =>
    post<IdentifyResponse>("/appointments/identify", { phone, otp }),
};

// ── Guest booking identity (M19.9-FIX6) ────────────────────────────────────────
export interface PatientRosterEntry {
  id: string;
  name: string;
  age: number | null;
}

export interface IdentifyResponse {
  verified: boolean;
  patients: PatientRosterEntry[];
}

// ── Dual-mode scheduling: live tracker (M19.9 P2D) ─────────────────────────────
export interface TrackerSnapshot {
  appointment_id: string;
  is_opd: boolean;
  status: "confirmed" | "completed" | "cancelled" | "no_show" | "waiting" | "in_consultation";
  doctor_name: string;
  token_number: number | null;
  current_serving_token: number | null;
  position_in_queue: number | null;
  estimated_visit_time: string | null;   // ISO datetime
  eta_minutes_remaining: number | null;
  session_id: string | null;
  session_status: "SCHEDULED" | "ACTIVE" | "CLOSED" | null;
  session_date: string;
}

/** Live queue events pushed over the session SSE stream (P2D). */
export type QueueStreamEvent =
  | { type: "session_started"; session_id: string; at: string }
  | { type: "token_called"; calling_token: number; called_at: string }
  | { type: "token_completed"; completed_token: number; duration_minutes: number | null; new_avg: number }
  | { type: "token_skipped"; skipped_token: number }
  | { type: "eta_recomputed"; token_number: number; estimated_visit_time: string }
  | { type: "session_ended"; session_id: string; at: string };

// ── Dual-mode scheduling: OPD sessions + token booking (M19.9 P2B) ─────────────
export interface OpdSessionOption {
  id: string;
  session_date: string;       // ISO "YYYY-MM-DD"
  weekday: string;            // "Mon" …
  start_time: string;         // "HH:MM"
  end_time: string;           // "HH:MM"
  max_capacity: number;
  tokens_issued: number;
  tokens_remaining: number;
  is_full: boolean;
  status: "SCHEDULED" | "ACTIVE" | "CLOSED";
}

export interface TeleconsultDay {
  date: string;
  weekday: string;
  free_slots: number;
}

export interface DoctorSessionsResponse {
  doctor_id: string;
  opd_sessions: OpdSessionOption[];
  teleconsult_days: TeleconsultDay[];
}

/** Shared guest-identity fields (M19.9-FIX6). Signed-in patients omit all of
 *  these — the API uses their JWT. Guests send a verified `phone` plus either
 *  an existing `patient_id` (from the roster) or a new patient. */
export interface GuestIdentityFields {
  phone?: string;
  patient_id?: string;
  new_patient_name?: string;
  new_patient_dob?: string;   // ISO "YYYY-MM-DD"
}

export interface OpdBookingRequest extends GuestIdentityFields {
  session_id: string;
  chief_complaint?: string;
}

export interface SlotGuestBookingRequest extends GuestIdentityFields {
  slot_id: string;
  chief_complaint?: string;
}

export interface OpdBookingResponse {
  appointment_id: string;
  token_number: number;
  estimated_visit_time: string;   // ISO datetime
  queue_position: number;
  session_date: string;
  start_time: string;
  doctor_name: string;
  avg_consultation_minutes: number;
}

export const sessionsApi = {
  /** OPD sessions + Teleconsult availability for a doctor over a window
   *  (defaults to 14 days). Powers the dual-mode booking picker. */
  forDoctor: (doctorId: string, from?: string, to?: string) => {
    const qs = new URLSearchParams();
    if (from) qs.set("from", from);
    if (to) qs.set("to", to);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return get<DoctorSessionsResponse>(`/doctors/${doctorId}/sessions${suffix}`);
  },
  /** Absolute URL for the live queue SSE stream (consumed via native
   *  EventSource — events carry no PII so the stream needs no auth). */
  streamUrl: (sessionId: string) => `${BASE}/sessions/${sessionId}/stream`,
};

// ── Aria-Voice Command Centre ───────────────────────────────────────────────
//
// Read side of the telephony agent: call history, per-call drill-down,
// analytics overview, agent health, and the live SSE stream. All endpoints are
// role-gated server-side to `command_centre` / `admin` (see backend
// app/routers/voice.py). Shapes mirror app/schemas/voice.py.

/** One transcript turn of a call. `role` ∈ caller | agent | grounding | system. */
export interface VoiceTurn {
  seq: number;
  role: string;
  text: string;
  language: string | null;
  stt_confidence: number | null;
  llm_ttft_ms: number | null;
  tts_ttfb_ms: number | null;
  grounding_source: string | null; // kb | doctor_search | both | none
  at: string;
}

/** Post-call intelligence row (filled by the Phase-3 pipeline). */
export interface VoiceCallAnalytics {
  intent: string | null;
  intent_confidence: number | null;
  sentiment: string | null; // positive | neutral | negative
  sentiment_score: number | null;
  resolution: string | null;
  entities: Record<string, unknown>;
  flags: unknown[];
  summary: string | null;
  unresolved_query: string | null;
  provider: string | null;
  model_used: string | null;
  processing_status: string; // pending | processing | done | failed
  processed_at: string | null;
}

/** Call-history row. `id` enables reuse with the generic `DataTable`. */
export interface VoiceCallSummary {
  id: string;
  call_sid: string;
  caller_msisdn_masked: string | null; // DPDP: masked, never the raw number
  language: string | null;
  status: string; // active | completed | dropped | failed | escalated
  outcome: string | null;
  department: string | null;
  hospital: string | null;
  turn_count: number;
  escalated: boolean;
  started_at: string;
  ended_at: string | null;
  duration_seconds: number | null;
}

/** Per-call drill-down: summary + transcript + analytics + consent. */
export interface VoiceCallDetail extends VoiceCallSummary {
  consent_captured: boolean;
  consent_policy_version: string | null;
  escalation_reason: string | null;
  turns: VoiceTurn[];
  analytics: VoiceCallAnalytics | null;
}

export interface VoiceCallList {
  items: VoiceCallSummary[];
  total: number;
  page: number;
  page_size: number;
}

/** Generic {label, value} chart point. */
export interface VoiceLabeledCount {
  label: string;
  value: number;
}

export interface VoiceKpis {
  total_calls: number;
  resolved: number;
  escalated: number;
  dropped: number;
  resolution_rate: number;
  escalation_rate: number;
  avg_handle_time_seconds: number;
  active_calls: number;
}

export interface VoiceAnalyticsOverview {
  window_days: number;
  kpis: VoiceKpis;
  today: VoiceKpis;
  volume_by_day: VoiceLabeledCount[];
  peak_hours: VoiceLabeledCount[];
  language_distribution: VoiceLabeledCount[];
  top_intents: VoiceLabeledCount[];
  sentiment_distribution: VoiceLabeledCount[];
}

export interface VoiceHealthAlert {
  level: string; // warning | critical
  metric: string;
  message: string;
}

export interface VoiceAgentHealthSnapshot {
  ts: string | null;
  sarvam_llm_ttft_ms: number | null;
  sarvam_stt_latency_ms: number | null;
  sarvam_tts_ttfb_ms: number | null;
  sarvam_error_rate: number | null;
  sarvam_status: string | null;
  exotel_webhook_ok: boolean | null;
  active_calls: number | null;
  uptime_seconds: number | null;
  rss_mb: number | null;
  tunnel_url: string | null;
}

export interface VoiceHealth {
  status: string; // ok | degraded | down | unknown
  latest: VoiceAgentHealthSnapshot | null;
  alerts: VoiceHealthAlert[];
}

/** Live SSE event shapes published on the `voice:live` broker channel. */
export type VoiceLiveEvent =
  | { type: "call_started"; call: Partial<VoiceCallSummary> & { id: string; call_sid: string } }
  | {
      type: "turn";
      call_sid: string;
      turn: {
        seq: number;
        role: string;
        text: string;
        language: string | null;
        grounding_source: string | null;
        llm_ttft_ms: number | null;
        at: string | null;
      };
    }
  | { type: "call_ended"; call_sid: string; status: string; outcome: string | null; duration_seconds: number | null };

export interface VoiceCallFilters {
  page?: number;
  pageSize?: number;
  status?: string;
  outcome?: string;
  language?: string;
  department?: string;
}

export const voiceApi = {
  /** Analytics overview (KPIs + chart series) over a rolling window. */
  overview: (windowDays = 7) =>
    get<VoiceAnalyticsOverview>(`/voice/analytics/overview?window_days=${windowDays}`),

  /** Paginated, filtered call history (newest first). */
  calls: (f: VoiceCallFilters = {}) => {
    const qs = new URLSearchParams();
    qs.set("page", String(f.page ?? 1));
    qs.set("page_size", String(f.pageSize ?? 25));
    if (f.status) qs.set("status", f.status);
    if (f.outcome) qs.set("outcome", f.outcome);
    if (f.language) qs.set("language", f.language);
    if (f.department) qs.set("department", f.department);
    return get<VoiceCallList>(`/voice/calls?${qs.toString()}`);
  },

  /** Per-call drill-down (transcript + analytics). */
  call: (id: string) => get<VoiceCallDetail>(`/voice/calls/${id}`),

  /** Snapshot of currently-active calls (Live Monitor's initial paint). */
  liveSnapshot: () => get<VoiceCallSummary[]>(`/voice/live`),

  /** Latest agent-health snapshot + derived alerts. */
  health: () => get<VoiceHealth>(`/voice/health`),

  /** Absolute URL for the live SSE stream. EventSource can't send headers, so
   *  the JWT is passed as a query param and validated server-side (the stream
   *  carries transcript text, so it is role-gated unlike the OPD queue stream). */
  liveStreamUrl: (token: string) =>
    `${BASE}/voice/live/stream?token=${encodeURIComponent(token)}`,
};

// ── WhatsApp Command Centre (Aria-on-WhatsApp Phase 7) ────────────────────────
//
// Conversation analytics for the WhatsApp bot. Role-gated to
// `command_centre` / `admin` server-side, the same identity the voice Command
// Centre uses.
//
// Note the PII contract these types encode: list rows carry `wa_id_masked`
// only, and `wa_id` exists solely on the detail payload — the endpoint that
// serves it writes an audit row naming the reader. Don't reintroduce a raw
// number into a list type.

export interface WaLabeledCount { label: string; count: number }
export interface WaLabeledValue { label: string; value: number }

export interface WaKpis {
  conversations: number;
  messages: number;
  active_contacts: number;
  daily_active_users: number;
  avg_turns_per_conversation: number;
  avg_session_seconds: number;
  /** % of conversations the bot resolved with no human hand-off. */
  containment_rate: number;
  fallback_rate: number;
  escalation_rate: number;
  negative_rate: number;
  prompt_tokens: number;
  completion_tokens: number;
  est_cost_inr: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
}

export interface WaOverview {
  window_days: number;
  kpis: WaKpis;
  today: WaKpis;
  volume_by_day: WaLabeledCount[];
  peak_hours: WaLabeledCount[];
  language_distribution: WaLabeledCount[];
  top_intents: WaLabeledCount[];
  sentiment_distribution: WaLabeledCount[];
  resolution_distribution: WaLabeledCount[];
}

export interface WaConversationSummary {
  id: string;
  wa_id_masked: string;
  patient_id: string | null;
  display_name: string | null;
  status: string;
  entry_stage: string | null;
  end_reason: string | null;
  language: string | null;
  started_at: string;
  last_message_at: string;
  duration_seconds: number | null;
  message_count: number;
  turn_count: number;
  fallback_count: number;
  escalated: boolean;
  resolution: string | null;
  sentiment: string | null;
  sentiment_score: number | null;
  primary_intent: string | null;
  est_cost_inr: number;
}

export interface WaConversationList {
  items: WaConversationSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface WaMessage {
  id: string;
  seq: number | null;
  direction: "inbound" | "outbound";
  message_type: string;
  status: string;
  body_text: string | null;
  template_name: string | null;
  error_detail: string | null;
  created_at: string;
  sent_at: string | null;
  delivered_at: string | null;
  read_at: string | null;
  sentiment: string | null;
  sentiment_score: number | null;
  intent: string | null;
  is_fallback: boolean;
  escalation_requested: boolean;
  latency_ms: number | null;
  llm_latency_ms: number | null;
  prompt_tokens: number;
  completion_tokens: number;
}

export interface WaConversationDetail {
  conversation: WaConversationSummary;
  /** Unmasked — only present on this payload, and the read is audited. */
  wa_id: string;
  messages: WaMessage[];
  summary: string | null;
  unresolved_query: string | null;
  intent_path: string[];
  sentiment_trajectory: number[];
  topics: string[];
  flags: string[];
  csat_score: number | null;
  analyzer: string | null;
}

export interface WaSentimentTrendPoint {
  date: string;
  positive: number;
  neutral: number;
  negative: number;
  frustrated: number;
  avg_score: number;
}

export interface WaHeatmapCell {
  weekday: number;
  hour: number;
  count: number;
  avg_score: number;
}

export interface WaSentimentTrends {
  window_days: number;
  trend: WaSentimentTrendPoint[];
  heatmap: WaHeatmapCell[];
  flagged: WaConversationSummary[];
}

export interface WaUnansweredQuestion {
  question: string;
  occurrences: number;
  last_seen_at: string;
  example_conversation_id: string | null;
}

export interface WaIntentInsights {
  window_days: number;
  top_intents: WaLabeledCount[];
  top_topics: WaLabeledCount[];
  unanswered: WaUnansweredQuestion[];
}

export interface WaFunnelStep {
  step: number;
  event_type: string;
  label: string;
  count: number;
  conversion: number;
  drop_off: number;
}

export interface WaFunnels {
  window_days: number;
  booking_funnel: WaFunnelStep[];
}

export interface WaTemplatePerformance {
  template_name: string;
  sent: number;
  delivered: number;
  read: number;
  failed: number;
  delivery_rate: number;
  read_rate: number;
}

export interface WaHealthAlert {
  level: "warning" | "critical";
  metric: string;
  message: string;
}

export interface WaBotHealth {
  window_days: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  fallback_rate: number;
  failed_send_rate: number;
  pending_analytics: number;
  prompt_tokens: number;
  completion_tokens: number;
  est_cost_inr: number;
  cost_by_day: WaLabeledValue[];
  templates: WaTemplatePerformance[];
  alerts: WaHealthAlert[];
}

export interface WaConversationFilters {
  page?: number;
  pageSize?: number;
  dateFrom?: string;
  dateTo?: string;
  phone?: string;
  sentiment?: string;
  intent?: string;
  resolution?: string;
  language?: string;
  escalated?: boolean;
}

export const whatsappAnalyticsApi = {
  /** KPIs + chart series over a rolling window. */
  overview: (windowDays = 7) =>
    get<WaOverview>(`/whatsapp/analytics/overview?window_days=${windowDays}`),

  /** Server-filtered, paginated conversation list (masked numbers only). */
  conversations: (f: WaConversationFilters = {}) => {
    const qs = new URLSearchParams();
    qs.set("page", String(f.page ?? 1));
    qs.set("page_size", String(f.pageSize ?? 25));
    if (f.dateFrom) qs.set("date_from", f.dateFrom);
    if (f.dateTo) qs.set("date_to", f.dateTo);
    if (f.phone) qs.set("phone", f.phone);
    if (f.sentiment) qs.set("sentiment", f.sentiment);
    if (f.intent) qs.set("intent", f.intent);
    if (f.resolution) qs.set("resolution", f.resolution);
    if (f.language) qs.set("language", f.language);
    if (f.escalated !== undefined) qs.set("escalated", String(f.escalated));
    return get<WaConversationList>(`/whatsapp/analytics/conversations?${qs.toString()}`);
  },

  /** Per-conversation drill-down. Server audits this read. */
  conversation: (id: string) =>
    get<WaConversationDetail>(`/whatsapp/analytics/conversations/${id}`),

  /** Daily sentiment mix, weekday×hour heatmap, flagged queue. */
  sentimentTrends: (windowDays = 30) =>
    get<WaSentimentTrends>(`/whatsapp/analytics/sentiment/trends?window_days=${windowDays}`),

  /** Top intents/topics + the unanswered-question knowledge-gap queue. */
  intents: (windowDays = 30) =>
    get<WaIntentInsights>(`/whatsapp/analytics/intents?window_days=${windowDays}`),

  /** Booking funnel with per-step conversion and drop-off. */
  funnels: (windowDays = 30) =>
    get<WaFunnels>(`/whatsapp/analytics/funnels?window_days=${windowDays}`),

  /** Latency percentiles, spend, template delivery quality, alerts. */
  health: (windowDays = 7) =>
    get<WaBotHealth>(`/whatsapp/analytics/health?window_days=${windowDays}`),

  /** CSV of conversation metadata (never message bodies). Audited server-side. */
  exportCsv: (windowDays = 30) =>
    getText(`/whatsapp/analytics/conversations/export?window_days=${windowDays}`),
};

// ── Patient portal ────────────────────────────────────────────────────────────
//
// The backend speaks `full_name` / `date_of_birth` / `ai_health_score`; the
// UI was written against `name` / `dob` / `health_score`. `toPatientProfile`
// bridges the gap so pages can keep using friendly names.

interface BackendPatientDashboard {
  patient: BackendPatientProfile;
  latest_vitals: VitalRecord | null;
  upcoming_appointments: AppointmentSummary[];
  active_medications: MedicationSummary[];
  risk_scores: RiskScore[];
}

export const portalApi = {
  dashboard: async (): Promise<PatientDashboard> => {
    const raw = await get<BackendPatientDashboard>("/patients/me/dashboard");
    const mobile = useAppStore.getState().mobile ?? "";
    return {
      patient: toPatientProfile(raw.patient, mobile),
      latest_vitals: raw.latest_vitals,
      upcoming_appointments: raw.upcoming_appointments,
      active_medications: raw.active_medications,
      risk_scores: raw.risk_scores,
    };
  },
  vitals: () => get<VitalRecord[]>("/patients/me/vitals"),
  records: () => get<HealthRecord[]>("/patients/me/records"),
  medications: () => get<Medication[]>("/patients/me/medications"),
  /** PATCH the signed-in patient's own profile (partial update). */
  updateProfile: async (body: PatientProfileUpdate): Promise<PatientProfile> => {
    const raw = await request<BackendPatientProfile>("/patients/me/profile", {
      method: "PATCH",
      body: JSON.stringify(body),
    });
    return toPatientProfile(raw, useAppStore.getState().mobile ?? "");
  },
  /** Regenerate the patient's AI health score + personalised summary.
   *  Runs the LangGraph pipeline on the backend (score → summarise) over
   *  the patient's real vitals, labs, medications and diagnoses. */
  regenerateInsights: (language: "en" | "hi" = "en") =>
    post<HealthInsightsResponse>(`/patients/me/ai-insights/regenerate?language=${language}`),
  /** "My admission" card — active stay, or the recently-discharged one
   *  still carrying a signed summary. `null` when neither applies. */
  myAdmission: () => get<PatientAdmissionCard | null>("/patients/me/admission"),
};

export interface PatientAdmissionCard {
  admission_id: string;
  status: string;
  ward_name: string | null;
  bed_number: string | null;
  doctor_name: string | null;
  admitted_at: string;
  discharged_at: string | null;
  day_count: number;
  billing_account_id: string | null;
  discharge_summary_final_text: string | null;
}

// ── Health insights types (AI score + summary returned by the LangGraph
//    pipeline at POST /api/patients/me/ai-insights/regenerate) ──────────────
export interface HealthInsightsFactor {
  label:  string;
  impact: "+" | "-" | "~";
  note:   string;
}
export interface HealthInsightsResponse {
  score:        number;
  delta:        number;
  summary:      string;
  factors:      HealthInsightsFactor[];
  generated_at: string;
  model:        string;
  ai_enabled:   boolean;
}

// ── Caregiver subsystem ──────────────────────────────────────────────────────
//
// One caregiver = one signed-in patient who has been promoted to manage one
// or more dependents (children under 18, elderly relatives, spouses, court-
// appointed wards). The subsystem mirrors the backend `/api/caregiver/*`
// routes and the schemas in `app/schemas/caregiver.py`.

export type CaregiverRelationshipType =
  | "parent_of_minor" | "guardian_of_minor"
  | "adult_child_of_elder" | "legal_guardian" | "spouse_caregiver";

export type CaregiverRelationshipStatus =
  | "pending_consent" | "active" | "suspended"
  | "revoked" | "expired" | "pending_review";

export interface CaregiverPermissions {
  can_view_records:       boolean;
  can_book_appointments:  boolean;
  can_manage_medications: boolean;
  can_manage_devices:     boolean;
  can_view_billing:       boolean;
  can_download_reports:   boolean;
  can_share_records:      boolean;
  can_update_profile:     boolean;
  can_link_abha:          boolean;
}

export interface CaregiverProfileResponse {
  id: string;
  is_caregiver: boolean;
  caregiver_verified: boolean;
  caregiver_verified_at: string | null;
  max_dependents_allowed: number;
  active_dependent_count: number;
  agreement_version: string | null;
}

export interface DependentSummary {
  patient_id: string;
  relationship_id: string;
  full_name: string;
  age: number | null;
  gender: string | null;
  is_minor: boolean;
  relationship_type: CaregiverRelationshipType;
  status: CaregiverRelationshipStatus;
  permissions: CaregiverPermissions;
  photo_initials: string | null;
}

export interface DependentDetails extends DependentSummary {
  date_of_birth: string | null;
  blood_group: string | null;
  conditions: string[];
  allergies: string[];
  emergency_contact: { name?: string; relation?: string; phone?: string } | null;
  address_line1: string | null;
  address_line2: string | null;
  landmark: string | null;
  city: string | null;
  district: string | null;
  state: string | null;
  country: string | null;
  pincode: string | null;
  consent_method: string | null;
  consent_granted_at: string | null;
  expires_at: string | null;
}

export interface AddDependentRequest {
  relationship_type: CaregiverRelationshipType;
  dependent: {
    first_name: string;
    last_name: string;
    date_of_birth: string;            // YYYY-MM-DD
    gender: "male" | "female" | "other";
    blood_group?: string | null;
    dependent_phone?: string | null;
  };
}

export interface AddDependentResponse {
  relationship_id: string;
  patient_id: string;
  status: CaregiverRelationshipStatus;
  consent_token: string;
  requires_otp: boolean;
  otp_target_phone: string | null;     // masked
}

export interface ConsentOtpResponse {
  sent: boolean;
  expires_in_seconds: number;
  masked_phone: string | null;
  /** Populated only in dev mode so QA can complete the flow without SMS. */
  dev_otp: string | null;
}

export interface RelationshipMutationResponse {
  relationship_id: string;
  status: CaregiverRelationshipStatus;
}

export interface DependentProfileUpdate {
  full_name?: string;
  blood_group?: string | null;
  conditions?: string[];
  allergies?: string[];
  emergency_contact?: { name?: string; relation?: string; phone?: string } | null;
  address_line1?: string | null;
  address_line2?: string | null;
  landmark?: string | null;
  city?: string | null;
  district?: string | null;
  state?: string | null;
  country?: string | null;
  pincode?: string | null;
}

export const caregiverApi = {
  /** Idempotently fetch or create the caregiver profile. */
  myProfile: () => get<CaregiverProfileResponse>("/caregiver/profile"),
  listDependents: () => get<DependentSummary[]>("/caregiver/dependents"),
  getDependent: (patientId: string) =>
    get<DependentDetails>(`/caregiver/dependents/${patientId}`),
  updateDependent: (patientId: string, body: DependentProfileUpdate) =>
    patch<DependentDetails>(`/caregiver/dependents/${patientId}`, body),
  addDependent: (body: AddDependentRequest) =>
    post<AddDependentResponse>("/caregiver/relationships", body),
  revokeRelationship: (relationshipId: string, reason?: string) =>
    request<RelationshipMutationResponse>(
      `/caregiver/relationships/${relationshipId}${reason ? `?reason=${encodeURIComponent(reason)}` : ""}`,
      { method: "DELETE" },
    ),
  requestConsentOtp: (relationshipId: string) =>
    post<ConsentOtpResponse>("/caregiver/consent/request-otp",
      { relationship_id: relationshipId }),
  verifyConsentOtp: (relationshipId: string, otp: string) =>
    post<RelationshipMutationResponse>("/caregiver/consent/verify-otp",
      { relationship_id: relationshipId, otp }),
  switchContext: (body: { context_type: "self" | "dependent"; dependent_patient_id?: string }) =>
    post<{ context_type: "self" | "dependent"; dependent_patient_id: string | null;
           dependent_full_name: string | null; permissions: CaregiverPermissions | null }>(
      "/caregiver/session/switch-context", body),
};

// ── Operations ────────────────────────────────────────────────────────────────
export const operationsApi = {
  /**
   * Fetches the combined command-centre payload for one facility.
   * Extended panels (network, flow, ED, OT, …) are optional — the live
   * backend may omit them until the ingestion pipeline lands, and the UI
   * hides any section whose data is absent.
   */
  dashboard: (facilityId: string) =>
    get<OpsDashboardData>(`/operations/dashboard?facility_id=${facilityId}`),
  /**
   * Advances an alert through its lifecycle (new → acknowledged → resolved).
   * `assignee` is required for the "assign" action.
   */
  updateAlert: (id: string, body: { action: OpsAlertAction; assignee?: string }) =>
    patch<OpsAlertDetail>(`/operations/alerts/${id}`, body),
  /**
   * Records the human decision on an AI recommendation (HITL gate) —
   * nothing is applied until an operator explicitly accepts.
   */
  decideRecommendation: (id: string, decision: OpsRecommendationDecision) =>
    post<OpsAlertDetail>(`/operations/alerts/${id}/recommendation`, { decision }),
};

// ── Grievance ─────────────────────────────────────────────────────────────────
export const grievanceApi = {
  submit: (body: GrievanceRequest) =>
    post<{ id: string; message: string }>("/grievance", body),
  list: () => get<GrievanceItem[]>("/grievance"),
  updateStatus: (id: string, status: GrievanceStatus) =>
    patch<GrievanceItem>(`/grievance/${id}/status`, { status }),
};

// ── Feedback ecosystem (Phase 0 — admin survey-builder) ──────────────────────
//
// Definition side of the shared feedback engine: bilingual question bank,
// versioned survey templates (draft → published, i18n-parity gate enforced
// server-side), and data-driven trigger rules. The manual event-fire method
// exists for demos until the Phase 1+ domain hooks land.

export type FeedbackScaleType = "likert5" | "nps" | "yes_no" | "text" | "tags";
export type FeedbackRespondentType = "patient" | "employee" | "doctor";
export type FeedbackInstrumentType =
  | "micro" | "opd" | "ipd" | "pulse" | "three_sixty" | "scorecard";
export type FeedbackTemplateStatus = "draft" | "published" | "retired";
export type FeedbackEventType =
  | "appointment_completed" | "encounter_closed" | "discharge_completed"
  | "grievance_resolved" | "manual";
export type FeedbackChannel = "portal" | "whatsapp";
export type FeedbackInvitationStatus =
  | "issued" | "reminded" | "completed" | "expired" | "cancelled";

export interface FeedbackQuestionItem {
  id: string;
  code: string;
  version: number;
  text_en: string;
  text_hi: string | null;
  scale_type: FeedbackScaleType;
  domain: string | null;
  population: FeedbackRespondentType | null;
  is_active: boolean;
}

export interface FeedbackTemplateItem {
  id: string;
  code: string;
  version: number;
  name_en: string;
  name_hi: string | null;
  instrument_type: FeedbackInstrumentType;
  status: FeedbackTemplateStatus;
  published_at: string | null;
  expiry_days: number;
  remind_after_days: number;
  question_count: number;
}

export interface FeedbackTemplateDetail extends FeedbackTemplateItem {
  questions: {
    id: string;
    question_id: string;
    sort_order: number;
    module: string | null;
    is_required: boolean;
    question: FeedbackQuestionItem | null;
  }[];
}

export interface FeedbackTriggerRuleItem {
  id: string;
  name: string;
  event_type: FeedbackEventType;
  template_id: string;
  delay_minutes: number;
  channel: FeedbackChannel;
  frequency_cap_days: number;
  is_active: boolean;
}

export interface FeedbackInvitationItem {
  id: string;
  token: string;
  template_id: string;
  trigger_rule_id: string | null;
  respondent_type: FeedbackRespondentType;
  channel: FeedbackChannel;
  status: FeedbackInvitationStatus;
  issued_at: string;
  deliver_at: string;
  remind_at: string | null;
  expires_at: string;
  completed_at: string | null;
}

export const feedbackApi = {
  listQuestions: () => get<FeedbackQuestionItem[]>("/feedback/admin/questions"),
  createQuestion: (body: {
    code: string;
    text_en: string;
    text_hi?: string | null;
    scale_type: FeedbackScaleType;
    domain?: string | null;
    population?: FeedbackRespondentType | null;
  }) => post<FeedbackQuestionItem>("/feedback/admin/questions", body),
  listTemplates: () => get<FeedbackTemplateItem[]>("/feedback/admin/templates"),
  createTemplate: (body: {
    code: string;
    name_en: string;
    name_hi?: string | null;
    instrument_type: FeedbackInstrumentType;
  }) => post<FeedbackTemplateItem>("/feedback/admin/templates", body),
  getTemplate: (id: string) => get<FeedbackTemplateDetail>(`/feedback/admin/templates/${id}`),
  attachQuestion: (
    templateId: string,
    body: { question_id: string; sort_order?: number; module?: string | null },
  ) =>
    post<FeedbackTemplateDetail["questions"][number]>(
      `/feedback/admin/templates/${templateId}/questions`,
      body,
    ),
  publishTemplate: (id: string) =>
    post<FeedbackTemplateDetail>(`/feedback/admin/templates/${id}/publish`),
  listTriggerRules: () => get<FeedbackTriggerRuleItem[]>("/feedback/admin/trigger-rules"),
  createTriggerRule: (body: {
    name: string;
    event_type: FeedbackEventType;
    template_id: string;
    delay_minutes?: number;
    channel?: FeedbackChannel;
    frequency_cap_days?: number;
  }) => post<FeedbackTriggerRuleItem>("/feedback/admin/trigger-rules", body),
  updateTriggerRule: (id: string, body: { is_active?: boolean }) =>
    patch<FeedbackTriggerRuleItem>(`/feedback/admin/trigger-rules/${id}`, body),
  listInvitations: () => get<FeedbackInvitationItem[]>("/feedback/admin/invitations"),
};

// ── Feedback ecosystem (Phase 1 — patient loop) ──────────────────────────────
//
// `feedbackPortalApi` powers the dashboard "How was your visit?" card
// (patient JWT; X-Acting-For is injected by the request wrapper, so a
// caregiver sees the dependent's pending surveys). `feedbackPublicApi`
// powers the tokenised survey wizard at /feedback/[token] — no auth; the
// single-use token is the capability, so the same page serves portal links
// and WhatsApp deep links.

export interface PortalFeedbackInvitation {
  token: string;
  template_name_en: string;
  template_name_hi: string | null;
  instrument_type: FeedbackInstrumentType;
  question_count: number;
  status: FeedbackInvitationStatus;
  issued_at: string;
  expires_at: string;
}

export interface PublicSurveyQuestion {
  question_id: string;
  text_en: string;
  text_hi: string | null;
  scale_type: FeedbackScaleType;
  is_required: boolean;
  sort_order: number;
  /** null = normal flow; "drilldown" = held back until a low rating. */
  module: string | null;
}

export interface PublicSurvey {
  token: string;
  template_name_en: string;
  template_name_hi: string | null;
  instrument_type: FeedbackInstrumentType;
  status: FeedbackInvitationStatus;
  expires_at: string;
  questions: PublicSurveyQuestion[];
}

export interface SurveyAnswerInput {
  question_id: string;
  score?: number | null;
  value_text?: string | null;
  value_json?: string[] | null;
}

export const feedbackPortalApi = {
  myInvitations: () => get<PortalFeedbackInvitation[]>("/feedback/portal/invitations"),
};

// Phase 3 — service graph, k-anonymous summaries, ESS surveys + recognition.

export interface ServiceEdgeItem {
  id: string;
  provider_department_id: string;
  consumer_department_id: string;
  template_id: string;
  cadence_days: number;
  is_active: boolean;
  last_run_at: string | null;
}

export interface DepartmentAggregateRow {
  department_id: string;
  department_name: string;
  responses: number;
  /** true ⇒ n < FEEDBACK_K_MIN and metric fields are nulled. */
  suppressed: boolean;
  avg_score: number | null;
  enps: number | null;
}

export interface RecognitionItem {
  id: string;
  from_name: string;
  to_name: string;
  message: string;
  created_at: string;
}

export interface ColleagueItem {
  id: string;
  full_name: string;
  department_name: string | null;
}

export const feedbackGraphApi = {
  listEdges: () => get<ServiceEdgeItem[]>("/feedback/admin/service-edges"),
  createEdge: (body: {
    provider_department_id: string;
    consumer_department_id: string;
    template_id: string;
    cadence_days?: number;
  }) => post<ServiceEdgeItem>("/feedback/admin/service-edges", body),
  updateEdge: (id: string, body: { is_active?: boolean }) =>
    patch<ServiceEdgeItem>(`/feedback/admin/service-edges/${id}`, body),
  pulseSummary: (days = 30) =>
    get<DepartmentAggregateRow[]>(`/feedback/admin/pulse/summary?days=${days}`),
  scorecardSummary: (days = 90) =>
    get<DepartmentAggregateRow[]>(`/feedback/admin/scorecards/summary?days=${days}`),
};

export const feedbackEmployeeApi = {
  myInvitations: () => get<PortalFeedbackInvitation[]>("/feedback/employee/invitations"),
  colleagues: () => get<ColleagueItem[]>("/feedback/employee/colleagues"),
  recognitions: () => get<RecognitionItem[]>("/feedback/employee/recognitions"),
  sendRecognition: (body: { to_employee_id: string; message: string }) =>
    post<RecognitionItem>("/feedback/employee/recognitions", body),
  my360: () => get<My360Item[]>("/feedback/employee/my-360"),
};

// Phase 4 — 360 review slates (admin) + doctor ops-flags & digest.

export type RaterRelation = "self" | "manager" | "peer" | "upward" | "cross_department";

export interface SlateRaterRow {
  id: string;
  rater_employee_id: string;
  rater_name: string;
  relation: string;
  invitation_status: string | null;
}

export interface SlateListItem {
  id: string;
  subject_name: string;
  status: string;
  synthesis_status: string;
  rater_count: number;
  completed_count: number;
}

export interface SlateDetail {
  id: string;
  cycle_id: string | null;
  subject_employee_id: string;
  template_id: string;
  status: string;
  synthesis_status: string;
  synthesis_draft: string | null;
  raters: SlateRaterRow[];
}

export interface My360Relation {
  relation: string;
  responses: number;
  suppressed: boolean;
  avg_score: number | null;
}

export interface My360Item {
  slate_id: string;
  status: string;
  relations: My360Relation[];
  /** Human-accepted synthesis only — pending drafts never appear here. */
  synthesis: string | null;
}

export const feedback360Api = {
  listSlates: () => get<SlateListItem[]>("/feedback/admin/review-slates"),
  createSlate: (body: { subject_employee_id: string; template_id: string; cycle_id?: string }) =>
    post<SlateDetail>("/feedback/admin/review-slates", body),
  getSlate: (id: string) => get<SlateDetail>(`/feedback/admin/review-slates/${id}`),
  addRater: (slateId: string, body: { rater_employee_id: string; relation: RaterRelation }) =>
    post<SlateRaterRow>(`/feedback/admin/review-slates/${slateId}/raters`, body),
  approve: (slateId: string) =>
    post<SlateDetail>(`/feedback/admin/review-slates/${slateId}/approve`),
  draftSynthesis: (slateId: string) =>
    post<SlateDetail>(`/feedback/admin/review-slates/${slateId}/synthesis/draft`),
  decideSynthesis: (slateId: string, accept: boolean) =>
    post<SlateDetail>(`/feedback/admin/review-slates/${slateId}/synthesis/decision`, { accept }),
};

export type OpsFlagCategory =
  | "lab_tat" | "pharmacy_availability" | "ot_readiness" | "nursing_support"
  | "equipment" | "it_systems" | "patient_safety";

export interface DoctorDigestData {
  days: number;
  response_count: number;
  nps: number | null;
  specialty_nps: number | null;
  domains: { domain: string; avg_score: number; n: number }[];
  case_mix_caveat: boolean;
}

// Phase 5 — leadership XM command centre (analytics portal).

export interface XmOverviewData {
  days: number;
  patient_nps: number | null;
  enps: number | null;
  ops_score: number | null;
  invitations_sent: number;
  responses: number;
  response_rate: number | null;
  recovery_open: number;
  recovery_breached: number;
}

export interface XmMatrixRow {
  department_id: string;
  department_name: string;
  pulse_avg: number | null;
  pulse_suppressed: boolean;
  enps: number | null;
  scorecard_avg: number | null;
  scorecard_suppressed: boolean;
  ops_flag_avg: number | null;
  ops_flag_count: number;
  patient_avg: number | null;
}

export interface XmTheme {
  theme: string;
  count: number;
}

export interface XmQueueItem {
  ticket_id: string;
  subject: string;
  status: string;
  assigned: boolean;
  age_hours: number;
  sla_breached: boolean;
}

export const feedbackXmApi = {
  overview: (days = 30) => get<XmOverviewData>(`/feedback/xm/overview?days=${days}`),
  matrix: (days = 90) => get<XmMatrixRow[]>(`/feedback/xm/matrix?days=${days}`),
  themes: (days = 30) => get<XmTheme[]>(`/feedback/xm/themes?days=${days}`),
  recoveryQueue: () => get<XmQueueItem[]>("/feedback/xm/recovery-queue"),
};

export const feedbackDoctorApi = {
  createOpsFlag: (body: {
    category: OpsFlagCategory;
    severity?: "routine" | "urgent";
    department_id?: string | null;
    rating?: number | null;
    note?: string | null;
  }) => post<{ signal_id: string; ticket_id: string | null }>("/feedback/doctor/ops-flags", body),
  digest: (days = 30) => get<DoctorDigestData>(`/feedback/doctor/digest?days=${days}`),
};

export const feedbackPublicApi = {
  getSurvey: (token: string) => get<PublicSurvey>(`/feedback/invitations/${token}`),
  submit: (
    token: string,
    body: {
      answers: SurveyAnswerInput[];
      language: string;
      consent_policy_version?: string | null;
    },
  ) =>
    post<{ response_id: string; submitted_at: string }>(
      `/feedback/invitations/${token}/responses`,
      body,
    ),
};

// ── Aria (LangGraph chat + in-chat booking) ──────────────────────────────────
//
// The Aria API is JSON-only (no SSE). Booking helpers wrap the in-chat
// appointment flow so guests can book without holding a JWT — the backend
// creates a lightweight patient record keyed by phone.

export interface AriaHistoryTurn {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface AriaChatRequest {
  message: string;
  session_id: string;
  language: string;
  voice_response: boolean;
  consent_given: boolean;
  conversation_history: AriaHistoryTurn[];
}

export interface AriaChatResponse {
  response: string;
  intent: string;
  language: string;
  requires_handoff: boolean;
  audio_base64: string;
  session_id: string;
}

export interface AriaBookingDoctor {
  id: string;
  full_name: string;
  specialty: string;
  hospital: string;
  city: string;
  consultation_fee: number;
  rating: number;
  languages: string[];
}

export interface AriaBookingSlot {
  id: string;
  date: string;
  start_time: string;
  end_time: string;
}

export interface AriaBookingSearchRequest {
  specialty?: string;
  city?: string;
  query?: string;
}

export interface AriaBookingSearchResponse {
  doctors: AriaBookingDoctor[];
}

export interface AriaBookingSlotsResponse {
  doctor_id: string;
  date: string;
  slots: AriaBookingSlot[];
}

/** One bookable OPD session — a token queue, not a clock-time slot.
 *  See `opd_booking_service.list_doctor_sessions` (M19.9 Phase 2B). */
export interface AriaOpdSession {
  id: string;
  session_date: string;   // ISO YYYY-MM-DD
  weekday: string;
  start_time: string;     // "HH:MM"
  end_time: string;       // "HH:MM"
  max_capacity: number;
  tokens_issued: number;
  tokens_remaining: number;
  is_full: boolean;
  status: "SCHEDULED" | "ACTIVE" | "CLOSED";
}

/** Per-day free Teleconsult slot count — the existing slot picker
 *  (`bookingSlots`) handles the actual time selection. */
export interface AriaTeleconsultDay {
  date: string;
  weekday: string;
  free_slots: number;
}

/** Dual-mode availability for a doctor — backs the mode/session step of
 *  the chip flow (`BookingFlow`). */
export interface AriaDoctorSessionsResponse {
  doctor_id: string;
  opd_sessions: AriaOpdSession[];
  teleconsult_days: AriaTeleconsultDay[];
}

export interface AriaBookingRequest {
  doctor_id: string;
  // Exactly one of these must be set, matching `appt_type`: OPD books a
  // token against an `opd_session`; Teleconsult books a clock-time `Slot`.
  slot_id?: string;
  session_id?: string;
  chief_complaint: string;
  patient_name?: string;
  patient_phone: string;
  patient_id?: string;
  appt_type: "opd" | "teleconsult";
  language: string;
  consent_given: boolean;
  /** Origin channel — stamps the DPDP consent purpose. The browser voice
   *  flow sends `"voice"`; chat/WhatsApp keep the default `"chat"`. */
  channel?: "chat" | "voice" | "whatsapp";
}

/** Rule-based triage result — maps spoken/typed symptoms to a specialty.
 *  Backs the "Book by Voice" specialty-routing step. See
 *  `backend/app/ai/symptom_router.py` (deterministic, no LLM call). */
export interface AriaTriageResponse {
  severity: "emergency" | "urgent" | "routine";
  recommended_specialty: string;
  specialty_id: string | null;
  emergency: boolean;
  confidence: number;
}

export interface AriaBookingResponse {
  success: boolean;
  appointment_id?: string;
  message: string;
  booking_reference?: string;
  // Populated only for OPD bookings (token-queue outcome).
  token_number?: number;
  estimated_visit_time?: string;
  queue_position?: number;
}

export const ariaApi = {
  /** Legacy SSE URL — old AriaWidget. Kept so existing imports don't break. */
  chatUrl: "/api/aria/chat-stream",
  /** New LangGraph round-trip — JSON in, JSON out. */
  chat: (body: AriaChatRequest) => post<AriaChatResponse>("/aria/chat", body),
  /** Rule-based symptom → specialty routing for the voice booking flow. */
  triage: (symptoms: string, language: "en" | "hi") =>
    post<AriaTriageResponse>("/aria/triage", { symptoms, language }),
  bookingSearch: (body: AriaBookingSearchRequest) =>
    post<AriaBookingSearchResponse>("/aria/booking/search", body),
  bookingSlots: (doctorId: string, date: string) =>
    get<AriaBookingSlotsResponse>(`/aria/booking/slots?doctor_id=${doctorId}&date=${date}`),
  doctorSessions: (doctorId: string, days = 14) => {
    const today = new Date();
    const to = new Date(today);
    to.setDate(to.getDate() + days);
    const iso = (d: Date) => d.toISOString().slice(0, 10);
    return get<AriaDoctorSessionsResponse>(
      `/doctors/${doctorId}/sessions?from=${iso(today)}&to=${iso(to)}`,
    );
  },
  bookingConfirm: (body: AriaBookingRequest) =>
    post<AriaBookingResponse>("/aria/booking/confirm", body),
  bookingLookup: (body: AriaManageLookupRequest) =>
    post<AriaManageLookupResponse>("/aria/booking/lookup", body),
  bookingCancel: (body: AriaCancelRequest) =>
    post<AriaBookingResponse>("/aria/booking/cancel", body),
  bookingReschedule: (body: AriaRescheduleRequest) =>
    post<AriaBookingResponse>("/aria/booking/reschedule", body),
};

export interface AriaManageLookupRequest {
  phone: string;
  booking_reference?: string;
  language: string;
}

export interface AriaManagedAppointment {
  id: string;
  doctor_id: string;
  doctor_name: string;
  appt_type: "opd" | "teleconsult";
  status: string;
  date: string;
  time: string;
  booking_reference?: string;
}

export interface AriaManageLookupResponse {
  appointments: AriaManagedAppointment[];
}

export interface AriaCancelRequest {
  appointment_id: string;
  reason?: string;
  language: string;
}

export interface AriaRescheduleRequest {
  appointment_id: string;
  slot_id?: string;
  session_id?: string;
  language: string;
}

// ── Search ────────────────────────────────────────────────────────────────────
export const searchApi = {
  query: (q: string) => get<SearchResult[]>(`/search?q=${encodeURIComponent(q)}`),
};

// ── Pharmacy ──────────────────────────────────────────────────────────────────
export interface PharmacyInventoryItem {
  id: string;
  name: string;
  category: string;
  stock: number;
  expires: string;
  status: "ok" | "low" | "critical" | "expiring";
}

export interface PharmacyRefillRequest {
  id: string;
  patient: string;
  medication: string;
  requested_at: string;
}

export interface PharmacySummary {
  sku_count: number;
  pending_refills: number;
  dispensed_today: number;
  low_stock: number;
  expiring_30d: number;
  inventory: PharmacyInventoryItem[];
  refill_queue: PharmacyRefillRequest[];
}

export const pharmacyApi = {
  summary: () => get<PharmacySummary>("/pharmacy/summary"),
  fulfillRefill: (id: string) =>
    post<{ id: string; status: string }>(`/pharmacy/refills/${id}/fulfill`),
};

// ── Doctor's Portal ───────────────────────────────────────────────────────────
export type QueueStatus =
  | "WAITING"
  | "ARRIVED"
  | "IN_CONSULT"
  | "DONE"
  | "NO_SHOW";

export interface QueueAppointment {
  id: string;
  token: number;
  patient_id: string;
  patient_name: string;
  patient_age: number;
  patient_gender: "M" | "F" | "O";
  chief_complaint: string;
  status: QueueStatus;
  wait_minutes: number;
  scheduled_at: string;       // ISO datetime
  is_emergency: boolean;
  emergency_reason: string | null;
}

export interface DoctorQueue {
  doctor_id: string;
  doctor_name: string;
  date: string;
  appointments: QueueAppointment[];
}

export interface EmergencyInsertRequest {
  patient_name: string;
  chief_complaint: string;
  reason: string;
}

// ── Patient canvas ────────────────────────────────────────────────────────────
export interface CanvasMedication {
  id: string;
  name: string;
  dose: string;
  frequency: string;
  start_date: string;
  with_food: boolean;
}

export interface CanvasVital {
  id: string;
  recorded_at: string;
  bp_systolic: number;
  bp_diastolic: number;
  heart_rate: number;
  spo2: number;
  weight_kg: number | null;
  temp_c: number | null;
  blood_sugar: number | null;
}

export interface CanvasVisit {
  id: string;
  date: string;
  encounter_type: "OPD" | "IPD" | "EMERGENCY";
  doctor: string;
  chief_complaint: string;
  diagnosis: string;
  notes_count: number;
}

export interface PatientCanvas {
  id: string;
  name: string;
  age: number;
  gender: "M" | "F" | "O";
  dob: string;
  mrn: string;
  blood_group: string;
  phone: string;
  allergies: string[];
  active_medications: CanvasMedication[];
  recent_vitals: CanvasVital[];
  visit_history: CanvasVisit[];
}

// ── Clinical notes ────────────────────────────────────────────────────────────
export type NoteStatus = "DRAFT" | "PENDING_COUNTERSIGNATURE" | "FINALIZED";
export type NoteType = "SOAP" | "PROGRESS" | "DISCHARGE";

export interface ClinicalNote {
  id: string;
  patient_id: string;
  doctor_id: string;
  doctor_name: string;
  note_type: NoteType;
  status: NoteStatus;
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
  ai_generated: boolean;
  parent_note_id: string | null;
  amendment_reason: string | null;
  version: number;
  countersigned_by: string | null;
  countersigned_by_name: string | null;
  countersigned_at: string | null;
  signed_at: string | null;
  created_at: string;
}

export interface CreateNoteRequest {
  patient_id: string;
  note_type?: NoteType;
  subjective?: string;
  objective?: string;
  assessment?: string;
  plan?: string;
  ai_generated?: boolean;
}

export interface UpdateNoteDraftRequest {
  subjective?: string;
  objective?: string;
  assessment?: string;
  plan?: string;
}

export interface AmendNoteRequest {
  reason: string;
  subjective?: string;
  objective?: string;
  assessment?: string;
  plan?: string;
}

// ── Doctor AI ─────────────────────────────────────────────────────────────────
export interface AIBriefRequest {
  patient_id: string;
  chief_complaint?: string;
}

export type AIBriefEvent =
  | { type: "token"; content: string }
  | { type: "done" }
  | { type: "error"; message: string };

export interface AISoapRequest {
  patient_id: string;
  transcript: string;
  specialty?: string;
}

export interface AISoapPayload {
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
}

export type AISoapEvent =
  | { type: "token"; content: string }
  | ({ type: "soap" } & AISoapPayload)
  | { type: "done" }
  | { type: "error"; message: string };

export type DrugInteractionSeverity = "MAJOR" | "MODERATE" | "MINOR";
export type DrugInteractionRisk = "HIGH" | "MEDIUM" | "LOW" | "NONE";

export interface DrugInteractionItem {
  drugs: string[];
  severity: DrugInteractionSeverity;
  description: string;
}

export interface AllergyConflictItem {
  drug: string;
  allergy: string;
  severity: DrugInteractionSeverity;
}

export interface DrugInteractionRequest {
  patient_id: string;
  new_drugs: string[];
  current_medications?: string[];
  allergies?: string[];
}

export interface DrugInteractionResult {
  interactions: DrugInteractionItem[];
  allergy_conflicts: AllergyConflictItem[];
  overall_risk: DrugInteractionRisk;
  recommendation: string;
}

export const doctorAiApi = {
  briefUrl:     "/api/doctor/ai/patient-brief",
  soapUrl:      "/api/doctor/ai/soap-generate",
  dischargeUrl: "/api/doctor/ai/discharge-summary",
  checkDrugInteraction: (body: DrugInteractionRequest) =>
    post<DrugInteractionResult>("/doctor/ai/drug-interaction", body),
};

// ── Prescriptions ────────────────────────────────────────────────────────────
export type DrugRoute =
  | "ORAL" | "IV" | "IM" | "SC" | "TOPICAL" | "INHALATION" | "OTHER";

export interface PrescriptionDrug {
  name: string;
  dose: string;
  frequency: string;
  route: DrugRoute;
  duration: string;
  instructions: string;
}

export type PrescriptionStatus = "DRAFT" | "SIGNED";

export interface Prescription {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_age: number;
  patient_gender: "M" | "F" | "O";
  doctor_id: string;
  doctor_name: string;
  doctor_reg_no: string;
  drugs: PrescriptionDrug[];
  interaction_result: DrugInteractionResult | null;
  icd10_codes: string[];
  diagnosis: string;
  status: PrescriptionStatus;
  signed_at: string | null;
  created_at: string;
}

export interface CreatePrescriptionRequest {
  patient_id: string;
  drugs: PrescriptionDrug[];
  diagnosis?: string;
  icd10_codes?: string[];
  interaction_result?: DrugInteractionResult | null;
}

export const prescriptionsApi = {
  listForPatient: (patientId: string) =>
    get<Prescription[]>(`/doctor/prescriptions/patient/${patientId}`),
  listForDoctor: () => get<Prescription[]>("/doctor/prescriptions"),
  get: (id: string) => get<Prescription>(`/doctor/prescriptions/${id}`),
  create: (body: CreatePrescriptionRequest) =>
    post<Prescription>("/doctor/prescriptions", body),
  sign: (id: string) =>
    patch<Prescription>(`/doctor/prescriptions/${id}/sign`),
};

// ── IPD ───────────────────────────────────────────────────────────────────────
export type AdmissionStatus = "ADMITTED" | "DISCHARGED";

export interface IPDAdmission {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_age: number;
  patient_gender: "M" | "F" | "O";
  primary_doctor_id: string;
  doctor_name: string;
  ward: string;
  bed_number: string;
  admission_diagnosis: string;
  status: AdmissionStatus;
  admitted_at: string;
  discharged_at: string | null;
  notes_count: number;
}

export interface DischargeSummary {
  admission_reason: string;
  hospital_course: string;
  procedures: string;
  medications_on_discharge: string;
  follow_up_plan: string;
}

export interface IPDAdmissionDetail extends IPDAdmission {
  progress_notes: ClinicalNote[];
  medications: CanvasMedication[];
  vitals: CanvasVital[];
  discharge_summary: DischargeSummary | null;
}

export interface SignDischargeRequest {
  admission_id: string;
  summary: DischargeSummary;
}

export type AIDischargeEvent =
  | { type: "token"; content: string }
  | ({ type: "discharge" } & DischargeSummary)
  | { type: "done" }
  | { type: "error"; message: string };

export interface AdviseAdmissionInput {
  patient_id: string;
  encounter_id?: string;
  urgency?: "routine" | "urgent" | "emergency";
  preferred_ward_type?: string;
  preferred_bed_class?: string;
  provisional_diagnosis?: string;
}

export interface AdviseAdmissionResult {
  id: string;
  status: string;
}

export const ipdApi = {
  list: () => get<IPDAdmission[]>("/doctor/ipd"),
  get: (id: string) => get<IPDAdmissionDetail>(`/doctor/ipd/${id}`),
  signDischarge: (id: string, summary: DischargeSummary) =>
    post<IPDAdmissionDetail>(`/doctor/ipd/${id}/discharge`, { summary }),
  adviseAdmission: (body: AdviseAdmissionInput) =>
    post<AdviseAdmissionResult>("/doctor/ipd/advise-admission", body),
};

// ── Doctor schedule ───────────────────────────────────────────────────────────
export type ScheduleSlotStatus = "AVAILABLE" | "BOOKED" | "BLOCKED";

export interface ScheduleSlot {
  id: string;
  date: string;          // YYYY-MM-DD
  start_time: string;    // HH:MM
  end_time: string;      // HH:MM
  status: ScheduleSlotStatus;
  appointment_id: string | null;
  patient_id: string | null;
  patient_name: string | null;
  chief_complaint: string | null;
  is_emergency: boolean;
  block_reason: string | null;
}

// M19.9 fix — Week View is availability-driven + mode-separated.
export type OpdWindowStatus = "PLANNED" | "SCHEDULED" | "ACTIVE" | "CLOSED";

export interface ScheduleOpdWindow {
  session_id: string | null;
  start_time: string;    // HH:MM
  end_time: string;      // HH:MM
  max_capacity: number;
  tokens_issued: number;
  tokens_completed: number;
  status: OpdWindowStatus;
}

export interface ScheduleTeleWindow {
  start_time: string;    // HH:MM
  end_time: string;      // HH:MM
  slot_minutes: number | null;
  slots: ScheduleSlot[];
  available: number;
  booked: number;
  blocked: number;
}

export interface ScheduleDay {
  date: string;          // YYYY-MM-DD
  weekday_short: string; // "Mon"
  is_today: boolean;
  is_weekend: boolean;
  opd_windows: ScheduleOpdWindow[];
  teleconsult_windows: ScheduleTeleWindow[];
  opd_capacity: number;
  opd_booked: number;
  tele_available: number;
  tele_booked: number;
  tele_blocked: number;
}

export interface ScheduleTotals {
  tele_available: number;
  tele_booked: number;
  tele_blocked: number;
  opd_capacity: number;
  opd_booked: number;
}

export interface DoctorSchedule {
  doctor_id: string;
  doctor_name: string;
  start_date: string;
  end_date: string;
  days: ScheduleDay[];
  totals: ScheduleTotals;
}

export type ScheduleSlotAction = "AVAILABLE" | "BLOCKED";

export interface ToggleSlotRequest {
  status: ScheduleSlotAction;
  block_reason?: string;
}

export interface BlockRangeRequest {
  date: string;
  start_time: string;
  end_time: string;
  reason: string;
}

export const scheduleApi = {
  get: (startDate?: string) =>
    get<DoctorSchedule>(
      `/doctor/schedule${startDate ? `?start=${encodeURIComponent(startDate)}` : ""}`
    ),
  setSlot: (slotId: string, body: ToggleSlotRequest) =>
    patch<ScheduleSlot>(`/doctor/schedule/slots/${slotId}`, body),
  blockRange: (body: BlockRangeRequest) =>
    post<{ blocked_slot_ids: string[] }>(`/doctor/schedule/block`, body),
};

// ── Doctor availability editor (M19.9 P2A — dual-mode scheduling) ──────────────
export type AvailabilityMode = "OPD" | "TELECONSULT";

export interface AvailabilityRule {
  id: string;
  weekday: number;            // 0=Mon … 6=Sun
  mode: AvailabilityMode;
  start_time: string;         // "HH:MM"
  end_time: string;           // "HH:MM"
  slot_duration_minutes: number | null;  // Teleconsult only
  max_capacity: number | null;           // OPD only — doctor's token cap
  is_active: boolean;
}

export interface AvailabilityRuleInput {
  weekday: number;
  mode: AvailabilityMode;
  start_time: string;
  end_time: string;
  slot_duration_minutes?: number | null;
  max_capacity?: number | null;
}

export interface AvailabilityOverride {
  id: string;
  override_date: string;      // ISO "YYYY-MM-DD"
  action: "CANCEL_ALL" | "ADD_WINDOW";
  mode: AvailabilityMode | null;
  start_time: string | null;
  end_time: string | null;
  slot_duration_minutes: number | null;
  max_capacity: number | null;
  reason: string | null;
}

export interface AvailabilityOverrideInput {
  override_date: string;
  action: "CANCEL_ALL" | "ADD_WINDOW";
  mode?: AvailabilityMode | null;
  start_time?: string | null;
  end_time?: string | null;
  slot_duration_minutes?: number | null;
  max_capacity?: number | null;
  reason?: string | null;
}

export interface AvailabilityListResponse {
  rules: AvailabilityRule[];
  overrides: AvailabilityOverride[];
}

export const availabilityApi = {
  list: () => get<AvailabilityListResponse>("/doctor/me/availability"),
  addRule: (body: AvailabilityRuleInput) =>
    post<AvailabilityRule>("/doctor/me/availability", body),
  updateRule: (id: string, body: AvailabilityRuleInput) =>
    patch<AvailabilityRule>(`/doctor/me/availability/${id}`, body),
  deleteRule: (id: string) =>
    del<void>(`/doctor/me/availability/${id}`),
  addOverride: (body: AvailabilityOverrideInput) =>
    post<AvailabilityOverride>("/doctor/me/availability/overrides", body),
  deleteOverride: (id: string) =>
    del<void>(`/doctor/me/availability/overrides/${id}`),
};

// ── Dual-mode scheduling: doctor OPD queue orchestrator (M19.9 P2C) ────────────
export type QueueTokenStatus = "waiting" | "in_consultation" | "completed" | "no_show";

export interface QueueTokenEntry {
  appointment_id: string;
  token_number: number;
  patient_id: string;
  patient_name: string;
  patient_age: number;
  patient_gender: "M" | "F" | "O";
  chief_complaint: string;
  status: QueueTokenStatus;
  is_walk_in: boolean;
  estimated_visit_time: string | null;   // ISO datetime
  actual_start_time: string | null;       // ISO datetime
}

export interface QueueTodayResponse {
  doctor_id: string;
  doctor_name: string;
  date: string;
  session_id: string | null;
  start_time?: string | null;
  end_time?: string | null;
  status?: "SCHEDULED" | "ACTIVE" | "CLOSED" | null;
  max_capacity: number;
  tokens_issued: number;
  tokens_completed: number;
  current_serving_token: number | null;
  walk_ins_beyond_cap: number;
  avg_consultation_minutes: number;
  now_serving: QueueTokenEntry | null;
  waiting: QueueTokenEntry[];
}

export interface WalkInRequest {
  patient_name: string;
  patient_phone?: string;
  chief_complaint?: string;
}

export interface WalkInResponse {
  appointment_id: string;
  token_number: number;
  estimated_visit_time: string;
  queue_position: number;
  session_date: string;
  start_time: string;
  doctor_name: string;
  avg_consultation_minutes: number;
  /** True when this walk-in overlaps another active appointment for the
   *  same patient (front-desk override issued it anyway). */
  overlap_warning?: boolean;
}

export const doctorQueueApi = {
  /** Today's OPD session + live token queue for the signed-in doctor. */
  today: () => get<QueueTodayResponse>("/doctor/me/queue/today"),
  /** Call the next waiting token into consultation. */
  callNext: () => post<QueueTodayResponse>("/doctor/me/queue/call-next"),
  /** Complete the token currently in consultation. */
  complete: (notes?: string) =>
    post<QueueTodayResponse>("/doctor/me/queue/complete", { notes }),
  /** Mark the in-consultation token as a no-show. */
  skip: () => post<QueueTodayResponse>("/doctor/me/queue/skip"),
  /** Issue a walk-in token (the only over-capacity path). */
  walkIn: (body: WalkInRequest) =>
    post<WalkInResponse>("/doctor/me/queue/walk-in", body),
  /** Raise/lower the live session cap. Lowering below issued tokens → 409. */
  setCapacity: (sessionId: string, maxCapacity: number) =>
    patch<QueueTodayResponse>(
      `/doctor/me/queue/session/${sessionId}/capacity`,
      { max_capacity: maxCapacity }
    ),
};

// ── Front Desk (Reception) Portal (M19.10) ─────────────────────────────────────
export interface FrontDeskPatient {
  id: string;
  name: string;
  phone: string | null;
  age: number | null;
  gender: string | null;
}

export interface FrontDeskDashboard {
  date: string;
  counts: {
    appointments: number;
    checked_in: number;
    waiting: number;
    completed: number;
    walk_ins: number;
    no_shows: number;
    expected_fee: number;
  };
  by_doctor: {
    doctor_id: string;
    doctor_name: string;
    waiting: number;
    checked_in: number;
    completed: number;
    next_token: number | null;
  }[];
}

export interface RegisterPatientInput {
  name: string;
  phone: string;
  dob?: string;          // YYYY-MM-DD
  gender?: string;       // male | female | other
}

/** Who reception is booking for + the walk-in override flag. Either an
 *  existing `patient_id` (from search/roster) or an inline guest
 *  (`patient_name` + `patient_phone`, no OTP). `is_walk_in` bypasses the
 *  cap/no-show/overlap block and returns an `overlap_warning` instead. */
export interface ReceptionBookingIdentity {
  patient_id?: string;
  patient_name?: string;
  patient_phone?: string;
  chief_complaint?: string;
  is_walk_in?: boolean;
}

export interface ReceptionOpdBookingResponse extends OpdBookingResponse {
  overlap_warning: boolean;
}

export interface ReceptionSlotBookingResponse {
  appointment: AppointmentSummary;
  overlap_warning: boolean;
}

export interface CheckinRow {
  appointment_id: string;
  patient_name: string;
  doctor_name: string;
  type: string;
  status: string;
  token_number: number | null;
  appointment_time: string;        // "HH:MM"
  checked_in_at: string | null;    // ISO datetime
  is_walk_in: boolean;
}

export interface CheckinBoard {
  date: string;
  rows: CheckinRow[];
}

// NOTE: money fields in the front-desk billing types below are integer
// **paise** (E1 invariant) — render with `formatINR()` at the UI edge.
export interface BillingRow {
  appointment_id: string;
  patient_name: string;
  doctor_name: string;
  type: string;
  status: string;
  token_number: number | null;
  appointment_time: string;        // "HH:MM"
  consultation_fee: number;        // paise
  invoice_id: string | null;
  invoice_number: string | null;
  paid: boolean;
  amount_paid: number | null;
}

export interface BillingBoard {
  date: string;
  rows: BillingRow[];
}

export interface InvoiceLineItemOut {
  description: string;
  quantity: number;
  unit_price: number;
  total: number;
}

export interface InvoiceDetail {
  invoice_id: string;
  invoice_number: string | null;
  invoice_date: string;
  status: string;
  hospital_name: string | null;
  patient_name: string;
  doctor_name: string | null;
  line_items: InvoiceLineItemOut[];
  subtotal: number;
  discount: number;
  tax: number;
  total: number;
  amount_paid: number;
  method: string | null;
  receipt_no: string | null;
  paid_at: string | null;
}

export interface CollectFeeInput {
  appointment_id: string;
  amount?: number;                 // paise; defaults to the doctor's consult fee
  method: string;                  // cash | card | upi | insurance
}

export const frontDeskApi = {
  today: (hospitalId?: string) =>
    get<FrontDeskDashboard>(`/front-desk/today${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  roster: (phone: string) =>
    get<FrontDeskPatient[]>(`/front-desk/patients?phone=${encodeURIComponent(phone)}`),
  searchPatients: (q: string) =>
    get<FrontDeskPatient[]>(`/front-desk/patients/search?q=${encodeURIComponent(q)}`),
  registerPatient: (body: RegisterPatientInput) =>
    post<FrontDeskPatient>("/front-desk/patients", body),
  bookOpd: (body: ReceptionBookingIdentity & { session_id: string }) =>
    post<ReceptionOpdBookingResponse>("/front-desk/book/opd", body),
  bookSlot: (body: ReceptionBookingIdentity & { slot_id: string }) =>
    post<ReceptionSlotBookingResponse>("/front-desk/book/slot", body),
  checkinBoard: (hospitalId?: string) =>
    get<CheckinBoard>(`/front-desk/checkin${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  checkIn: (appointmentId: string) =>
    post<CheckinRow>(`/front-desk/checkin/${appointmentId}`),
  billingBoard: (hospitalId?: string) =>
    get<BillingBoard>(`/front-desk/billing${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  collectFee: (body: CollectFeeInput) =>
    post<InvoiceDetail>("/front-desk/billing/collect", body),
  getInvoice: (invoiceId: string) =>
    get<InvoiceDetail>(`/front-desk/billing/invoice/${invoiceId}`),
};

// ── IPD Portal (Phase 2 — admissions desk, bed board, transfers, discharges,
//    admission requests, housekeeping). Distinct from `ipdApi` above, which
//    is the doctor portal's narrow `/doctor/ipd/*` client. ────────────────────

export interface IpdWard {
  id: string;
  hospital_id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  ward_type: string;
  floor: string | null;
  is_active: boolean;
  total_beds: number;
  occupied_beds: number;
  vacant_beds: number;
}

export interface IpdBed {
  id: string;
  ward_id: string;
  ward_code: string | null;
  ward_name: string | null;
  bed_number: string;
  status: string;
  bed_class: string | null;
  is_active: boolean;
}

export interface IpdBedBoardWard {
  ward: IpdWard;
  beds: IpdBed[];
}

export interface IpdAttendant {
  name: string;
  relation: string;
  phone: string;
  whatsapp_opt_in?: boolean;
}

export interface IpdAdmission {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_age: number | null;
  patient_gender: string | null;
  attending_doctor_id: string | null;
  doctor_name: string | null;
  ward_id: string | null;
  ward_name: string | null;
  bed_id: string | null;
  bed_number: string | null;
  status: string;
  admission_diagnosis: string | null;
  admitted_at: string;
  discharged_at: string | null;
  encounter_id: string | null;
  billing_account_id: string | null;
  admission_no: string | null;
  admission_type: string | null;
  admission_source: string | null;
  payer_mode: string | null;
  expected_discharge_at: string | null;
  attendant: IpdAttendant | null;
  discharge_type: string | null;
  discharge_notes: string | null;
}

export interface IpdTpaPreAuthInput {
  payer_id: string;
  policy_no?: string;
  member_id?: string;
  sum_insured_paise?: number;
  estimated_cost_paise?: number;
  preauth_no?: string;
  approved_amount_paise?: number;
  valid_until?: string;
  document_ref?: string;
}

export interface IpdAdmitInput {
  patient_id: string;
  bed_id?: string;
  attending_doctor_id?: string;
  hospital_id?: string;
  admission_diagnosis?: string;
  encounter_id?: string;
  billing_account_id?: string;
  admission_type?: string;
  admission_source?: string;
  payer_mode?: string;
  expected_discharge_at?: string;
  attendant?: IpdAttendant;
  admission_request_id?: string;
  capture_consent?: boolean;
  preauth?: IpdTpaPreAuthInput;
}

export interface IpdTransferInput {
  bed_id: string;
  reason?: string;
}

export interface IpdDischargeInput {
  free_bed_to?: "cleaning" | "vacant";
  discharge_type?: string;
  discharge_notes?: string;
}

export interface IpdAdmissionRequest {
  id: string;
  patient_id: string;
  patient_name: string;
  encounter_id: string | null;
  requested_by: string;
  doctor_name: string | null;
  urgency: string;
  preferred_ward_type: string | null;
  preferred_bed_class: string | null;
  provisional_diagnosis: string | null;
  status: string;
  decided_by: string | null;
  decided_at: string | null;
  admission_id: string | null;
  notes: string | null;
  created_at: string;
}

export interface IpdHousekeepingTask {
  id: string;
  bed_id: string;
  bed_number: string | null;
  ward_name: string | null;
  admission_id: string | null;
  status: string;
  assigned_to: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface IpdDashboardData {
  hospital_id: string | null;
  total_beds: number;
  occupied_beds: number;
  vacant_beds: number;
  cleaning_beds: number;
  blocked_beds: number;
  occupancy_pct: number;
  admissions_today: number;
  expected_discharges_today: number;
  expected_discharges_tomorrow: number;
  pending_admission_requests: number;
  pending_housekeeping_tasks: number;
  census: number;
  alos_days: number;
}

export interface IpdBillingClearance {
  admission_id: string;
  billing_account_id: string | null;
  outstanding_paise: number;
  is_clear: boolean;
  claim_status: string | null;
}

export interface IpdDischargeClearanceQueueItem {
  admission_id: string;
  admission_no: string | null;
  patient_name: string;
  ward_name: string | null;
  bed_number: string | null;
  workflow_id: string;
  workflow_state: string;
  initiated_at: string;
}

export type IpdClearanceType = "nursing" | "pharmacy" | "lab" | "billing";

export interface IpdDischargeWorkflow {
  id: string;
  admission_id: string;
  state: string;
  nursing_status: string;
  pharmacy_status: string;
  lab_status: string;
  billing_status: string;
  gate_pass_no: string | null;
}

export const ipdPortalApi = {
  wards: (hospitalId?: string) =>
    get<IpdWard[]>(`/ipd/wards${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  beds: (params?: { ward_id?: string; status?: string }) => {
    const q = new URLSearchParams();
    if (params?.ward_id) q.set("ward_id", params.ward_id);
    if (params?.status) q.set("status", params.status);
    const qs = q.toString();
    return get<IpdBed[]>(`/ipd/beds${qs ? `?${qs}` : ""}`);
  },
  bedBoard: (hospitalId?: string) =>
    get<IpdBedBoardWard[]>(`/ipd/bed-board${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  dashboard: (hospitalId?: string) =>
    get<IpdDashboardData>(`/ipd/dashboard${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  admissions: (params?: { status?: string; hospital_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.hospital_id) q.set("hospital_id", params.hospital_id);
    const qs = q.toString();
    return get<IpdAdmission[]>(`/ipd/admissions${qs ? `?${qs}` : ""}`);
  },
  admission: (id: string) => get<IpdAdmission>(`/ipd/admissions/${id}`),
  admit: (body: IpdAdmitInput) => post<IpdAdmission>("/ipd/admissions", body),
  transfer: (id: string, body: IpdTransferInput) =>
    post<IpdAdmission>(`/ipd/admissions/${id}/transfer`, body),
  discharge: (id: string, body?: IpdDischargeInput) =>
    post<IpdAdmission>(`/ipd/admissions/${id}/discharge`, body ?? {}),
  admissionRequests: (status?: string) =>
    get<IpdAdmissionRequest[]>(`/ipd/admission-requests${status ? `?status=${status}` : ""}`),
  decideAdmissionRequest: (id: string, decision: "approved" | "cancelled", notes?: string) =>
    patch<IpdAdmissionRequest>(`/ipd/admission-requests/${id}?decision=${decision}`, { notes }),
  housekeepingTasks: (params?: { status?: string; ward_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.ward_id) q.set("ward_id", params.ward_id);
    const qs = q.toString();
    return get<IpdHousekeepingTask[]>(`/ipd/housekeeping/tasks${qs ? `?${qs}` : ""}`);
  },
  updateHousekeepingTask: (id: string, body: { status: string; assigned_to?: string }) =>
    patch<IpdHousekeepingTask>(`/ipd/housekeeping/tasks/${id}`, body),
  setEdd: (id: string, expectedDischargeAt: string) =>
    patch<IpdAdmission>(`/ipd/admissions/${id}/edd`, { expected_discharge_at: expectedDischargeAt }),
  billingClearance: (id: string) =>
    get<IpdBillingClearance>(`/ipd/admissions/${id}/billing-clearance`),
  clearDischargeGate: (admissionId: string, clearanceType: IpdClearanceType) =>
    patch<IpdDischargeWorkflow>(`/ipd/admissions/${admissionId}/discharge/clearance`, {
      clearance_type: clearanceType,
    }),
};

// ── Slim OT (operation theatre) slate — IPD portal Phase 3, D8 ─────────────

export interface OtTheatre {
  id: string;
  hospital_id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  is_active: boolean;
}

export interface OtBooking {
  id: string;
  admission_id: string;
  patient_name: string | null;
  theatre_id: string;
  theatre_name: string | null;
  surgeon_id: string;
  surgeon_name: string | null;
  anaesthetist_id: string | null;
  anaesthetist_name: string | null;
  procedure_name: string;
  scheduled_start: string;
  scheduled_end: string;
  status: "scheduled" | "in_progress" | "completed" | "cancelled";
  notes: string | null;
}

export interface OtCreateBookingInput {
  admission_id: string;
  theatre_id: string;
  surgeon_id: string;
  anaesthetist_id?: string;
  procedure_name: string;
  scheduled_start: string;
  scheduled_end: string;
  notes?: string;
}

export const otApi = {
  theatres: (hospitalId?: string) =>
    get<OtTheatre[]>(`/ot/theatres${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  bookings: (params?: {
    surgeon_id?: string; admission_id?: string; status?: string; on_date?: string;
  }) => {
    const q = new URLSearchParams();
    if (params?.surgeon_id) q.set("surgeon_id", params.surgeon_id);
    if (params?.admission_id) q.set("admission_id", params.admission_id);
    if (params?.status) q.set("status", params.status);
    if (params?.on_date) q.set("on_date", params.on_date);
    const qs = q.toString();
    return get<OtBooking[]>(`/ot/bookings${qs ? `?${qs}` : ""}`);
  },
  createBooking: (body: OtCreateBookingInput) => post<OtBooking>("/ot/bookings", body),
  updateBookingStatus: (id: string, status: OtBooking["status"]) =>
    patch<OtBooking>(`/ot/bookings/${id}/status`, { status }),
};

export const doctorApi = {
  // Queue
  queue: () => get<DoctorQueue>("/doctor/queue"),
  updateStatus: (id: string, status: QueueStatus) =>
    patch<{ id: string; status: QueueStatus }>(
      `/doctor/queue/${id}/status`,
      { status }
    ),
  insertEmergency: (body: EmergencyInsertRequest) =>
    post<QueueAppointment>("/doctor/queue/emergency", body),

  // Patient canvas
  patient: (id: string) => get<PatientCanvas>(`/doctor/patients/${id}`),
  patientVitals: (id: string) => get<CanvasVital[]>(`/doctor/patients/${id}/vitals`),
  patientMedications: (id: string) =>
    get<CanvasMedication[]>(`/doctor/patients/${id}/medications`),
  patientHistory: (id: string) => get<CanvasVisit[]>(`/doctor/patients/${id}/history`),

  // Notes
  listNotes: (patientId: string) =>
    get<ClinicalNote[]>(`/doctor/notes/${patientId}`),
  getNote: (noteId: string) => get<ClinicalNote>(`/doctor/notes/note/${noteId}`),
  createNote: (body: CreateNoteRequest) => post<ClinicalNote>("/doctor/notes", body),
  updateDraft: (noteId: string, body: UpdateNoteDraftRequest) =>
    patch<ClinicalNote>(`/doctor/notes/note/${noteId}/draft`, body),
  signNote: (noteId: string) =>
    patch<ClinicalNote>(`/doctor/notes/note/${noteId}/sign`),
  amendNote: (noteId: string, body: AmendNoteRequest) =>
    post<ClinicalNote>(`/doctor/notes/note/${noteId}/amend`, body),
  countersignNote: (noteId: string) =>
    post<ClinicalNote>(`/doctor/notes/note/${noteId}/countersign`),

  // Notifications
  listNotifications: () => get<DoctorNotification[]>("/doctor/notifications"),
  markNotificationRead: (id: string) =>
    patch<DoctorNotification>(`/doctor/notifications/${id}/read`),
  markAllNotificationsRead: () =>
    post<{ updated: number }>("/doctor/notifications/read-all"),

  // Clinical templates
  listTemplates: (specialty?: string) =>
    get<ClinicalTemplate[]>(
      `/doctor/templates${specialty ? `?specialty=${encodeURIComponent(specialty)}` : ""}`
    ),
};

// ── Domain types ──────────────────────────────────────────────────────────────
export interface HospitalSummary {
  id: string;
  name: string;
  city: string;
  address: string;
  phone: string;
  emergency_phone: string;
  total_beds: number;
  icu_beds: number;
  established_year: number | null;
  nabh_accredited: boolean;
  image_url: string | null;
}

export interface HospitalDetail extends HospitalSummary {
  specialties: string[];
  lat: number | null;
  lng: number | null;
}

export interface Specialty {
  id: string;
  name: string;
  name_hi: string;
  icon: string;
  doctor_count: number;
}

export interface DoctorCard {
  id: string;
  name: string;
  specialty: string;
  specialty_hi: string;
  hospital: string;
  city: string;
  experience_years: number;
  rating: number;
  review_count: number;
  consultation_fee: number;
  languages: string[];
  available_days: string[];
  image_url: string | null;
  /** 5-digit state medical council registration number. Nullable to
   *  tolerate legacy rows seeded before the 0005 migration; production
   *  rows always carry one because the CSV importer generates it. */
  registration_number: string | null;
}

export interface DoctorDetail extends DoctorCard {
  qualifications: string[];
  bio: string;
  next_available: string | null;
}

export interface SlotGroup {
  date: string;
  slots: Slot[];
}

export interface Slot {
  id: string;
  start_time: string;
  end_time: string;
  is_available: boolean;
}

export interface AppointmentSummary {
  id: string;
  doctor_id: string;
  doctor_name: string;
  /**
   * Backend canonical specialty name (English). Older code in the codebase
   * may still reference `specialty` — kept as an alias getter on the API
   * response when needed.
   */
  specialty_name_en: string;
  hospital_name_en: string;
  appointment_date: string;
  appointment_time: string;
  status: "confirmed" | "completed" | "cancelled" | "no_show" | "waiting" | "in_consultation";
  type: "opd" | "teleconsult" | "emergency";
  chief_complaint: string | null;
  // M19.9 P2B — OPD token fields (null for Teleconsult / legacy).
  token_number?: number | null;
  estimated_visit_time?: string | null;
  is_walk_in?: boolean;
  /** Aliases — populated by `withAppointmentAliases()` for legacy components. */
  specialty?: string;
  hospital?: string;
  start_time?: string;
}

export interface BookAppointmentRequest {
  slot_id: string;
  type: "opd" | "teleconsult" | "emergency";
  chief_complaint?: string;
}

export interface PatientDashboard {
  patient: PatientProfile;
  latest_vitals: VitalRecord | null;
  upcoming_appointments: AppointmentSummary[];
  active_medications: MedicationSummary[];
  risk_scores: RiskScore[];
}

export interface PatientProfile {
  id: string;
  name: string;
  mobile: string;
  dob: string | null;            // ISO date — backend `date_of_birth`
  gender: string | null;
  blood_group: string | null;
  conditions: string[];
  allergies: string[];
  emergency_contact: { name?: string; relation?: string; phone?: string } | null;
  health_score: number | null;   // backend `ai_health_score`
  ai_summary: string | null;
  // Postal address (May 2026). Each field is independently nullable.
  address_line1: string | null;
  address_line2: string | null;
  landmark:      string | null;
  city:          string | null;
  district:      string | null;
  state:         string | null;
  country:       string | null;
  pincode:       string | null;
  // DPDP consents (May 2026). `data_processing` is always true for any
  // patient who completed registration — surfaced so the profile screen
  // can show the policy version + timestamp.
  consent_data_processing:    boolean;
  consent_data_processing_at: string | null;
  consent_marketing:          boolean;
  consent_marketing_at:       string | null;
  consent_abdm_sharing:       boolean;
  consent_abdm_sharing_at:    string | null;
  consent_policy_version:     string | null;
}

// Backend canonical shape returned by /patients/me/{dashboard,profile}.
// Kept private — callers always see the friendly `PatientProfile` shape via
// the transformer below.
interface BackendPatientProfile {
  id: string;
  user_id: string;
  full_name: string;
  date_of_birth: string | null;
  gender: string | null;
  blood_group: string | null;
  conditions: string[];
  allergies: string[];
  emergency_contact: { name?: string; relation?: string; phone?: string } | null;
  ai_health_score: number | null;
  ai_summary?: string | null;
  address_line1?: string | null;
  address_line2?: string | null;
  landmark?:      string | null;
  city?:          string | null;
  district?:      string | null;
  state?:         string | null;
  country?:       string | null;
  pincode?:       string | null;
  consent_data_processing?:    boolean;
  consent_data_processing_at?: string | null;
  consent_marketing?:          boolean;
  consent_marketing_at?:       string | null;
  consent_abdm_sharing?:       boolean;
  consent_abdm_sharing_at?:    string | null;
  consent_policy_version?:     string | null;
}

function toPatientProfile(b: BackendPatientProfile, mobile = ""): PatientProfile {
  return {
    id: b.id,
    name: b.full_name,
    mobile,
    dob: b.date_of_birth,
    gender: b.gender,
    blood_group: b.blood_group,
    conditions: b.conditions ?? [],
    allergies: b.allergies ?? [],
    emergency_contact: b.emergency_contact,
    health_score: b.ai_health_score,
    ai_summary: b.ai_summary ?? null,
    address_line1: b.address_line1 ?? null,
    address_line2: b.address_line2 ?? null,
    landmark:      b.landmark      ?? null,
    city:          b.city          ?? null,
    district:      b.district      ?? null,
    state:         b.state         ?? null,
    country:       b.country       ?? null,
    pincode:       b.pincode       ?? null,
    consent_data_processing:    Boolean(b.consent_data_processing),
    consent_data_processing_at: b.consent_data_processing_at ?? null,
    consent_marketing:          Boolean(b.consent_marketing),
    consent_marketing_at:       b.consent_marketing_at       ?? null,
    consent_abdm_sharing:       Boolean(b.consent_abdm_sharing),
    consent_abdm_sharing_at:    b.consent_abdm_sharing_at    ?? null,
    consent_policy_version:     b.consent_policy_version     ?? null,
  };
}

export interface VitalRecord {
  id: string;
  recorded_at: string;
  bp_systolic: number | null;
  bp_diastolic: number | null;
  heart_rate: number | null;
  spo2: number | null;
  weight_kg: number | null;
  blood_sugar: number | null;
}

export interface HealthRecord {
  id: string;
  record_type: string;
  title: string;
  file_url: string | null;
  recorded_at: string;
}

export interface Medication {
  id: string;
  name: string;
  dosage: string;
  frequency: string;
  start_date: string;
  end_date: string | null;
  refill_due: string | null;
  with_food: boolean;
}

export interface MedicationSummary {
  id: string;
  name: string;
  dosage: string;
  frequency: string;
  refill_due: string | null;
  with_food: boolean;
}

/**
 * Risk score chip rendered in the dashboard's Risk Assessment card.
 *
 * Field names mirror the backend `app/schemas/patient.py:RiskScore` and
 * the computed values from `patient_service._risk_scores()` — previously
 * the frontend declared `{condition, score}` but the backend returns
 * `{label, value, max_value}`, so the dashboard rendered empty pills.
 * Fixed May 2026 by aligning the type to the canonical wire shape.
 */
export interface RiskScore {
  label:     string;            // e.g. "Diabetes Risk"
  value:     number;            // 0–max_value
  max_value: number;            // typically 100
  level:     "low" | "moderate" | "high";
}

export interface OperationsData {
  facility_id: string;
  metrics: OperationsMetric[];
  alerts: OperationsAlert[];
  department_loads: DepartmentLoad[];
}

export interface OperationsMetric {
  key: string;
  value_current: number;
  value_total: number | null;
  unit: string;
  trend: "up" | "down" | "stable";
  alert_level: "ok" | "warn" | "critical";
  /** Optional rich-display fields used by the dashboard cards */
  delta_label?: string;     // e.g. "↑ 3% from yesterday"
  sub_label?: string;       // e.g. "Avg wait: 18 min"
  status_label?: string;    // e.g. "AI: No bottleneck"
  breakdown?: {             // e.g. surgeries done/pending split
    done: number;
    pending: number;
  };
}

export interface OperationsAlert {
  id: string;
  title?: string;
  message: string;
  severity: "ok" | "warn" | "critical";
  created_at: string;
}

export interface DepartmentLoad {
  department_name: string;
  load_percent: number;
  current_patients: number;
  average_wait_minutes: number;
}

// ── Operations command centre (extended dashboard) ───────────────────────────

export type OpsAlertStatus = "new" | "acknowledged" | "resolved";
export type OpsAlertAction = "acknowledge" | "assign" | "resolve";
export type OpsRecommendationDecision = "accepted" | "dismissed";

/**
 * Alert with the full action-centre lifecycle. Extends the basic wire shape
 * so existing consumers keep working; lifecycle fields are optional because
 * the live backend only persists `is_active`/`resolved_at` today.
 */
export interface OpsAlertDetail extends OperationsAlert {
  status?: OpsAlertStatus;
  department?: string;
  action_required?: string;
  /** AI-suggested next step awaiting explicit human accept/dismiss (HITL). */
  recommendation?: string;
  recommendation_decision?: OpsRecommendationDecision | null;
  assigned_to?: string | null;
  acknowledged_at?: string | null;
  resolved_at?: string | null;
}

/** One row of the cross-facility network band. */
export interface OpsNetworkFacility {
  facility_id: string;
  name: string;
  city: string;
  occupancy_pct: number;
  icu_free: number;
  opd_waiting: number;
  critical_alerts: number;
  status: "ok" | "warn" | "critical";
}

/** Generic labelled point for the census / occupancy trend charts. */
export interface OpsSeriesPoint {
  label: string;
  value: number;
}

/** Patient-flow funnel stage; labels resolve from `t.operations.flow.stages`. */
export interface OpsFlowStage {
  key: "arrivals" | "triaged" | "in_consult" | "admitted" | "discharged";
  count: number;
}

export interface OpsEdSnapshot {
  waiting: number;
  avg_wait_minutes: number;
  boarding: number;
  ambulances_enroute: number;
  triage_critical: number;
  triage_urgent: number;
  triage_standard: number;
}

export interface OpsWardOccupancy {
  ward: string;
  total_beds: number;
  occupied: number;
  cleaning: number;
  blocked: number;
}

export interface OpsCapacityForecast {
  expected_discharges: number;
  expected_admissions: number;
  net_free_beds_evening: number;
  confidence_pct: number;
}

export interface OpsTheatre {
  theatre: string;
  status: "in_use" | "turnover" | "idle" | "maintenance";
  /** Procedure name only — never patient-identifying data. */
  current_case: string | null;
  utilisation_pct: number;
}

export interface OpsOtSummary {
  utilisation_pct: number;
  cases_done: number;
  cases_total: number;
  avg_turnover_minutes: number;
  theatres: OpsTheatre[];
}

/** Cross-portal service-line tiles (lab / pharmacy / blood bank / staffing). */
export interface OpsServiceLines {
  lab_tat_minutes: number;
  lab_tat_target: number;
  lab_pending: number;
  pharmacy_pending: number;
  pharmacy_low_stock: number;
  blood_units_total: number;
  blood_groups_low: string[];
  staff_on_duty: number;
  staff_rostered: number;
  nurse_patient_ratio: string;
}

export interface OpsFinancePulse {
  /** INR, gross billed today. */
  revenue_today: number;
  collections_pct: number;
  pending_claims: number;
  /** INR, total value of pending claims. */
  claims_value: number;
}

/**
 * Combined command-centre payload — `GET /api/operations/dashboard`.
 * Core trio (metrics/alerts/department_loads) is always present; every
 * extended panel is optional and its section hides when absent, so the
 * page degrades gracefully against a backend that hasn't implemented it.
 */
export interface OpsDashboardData extends OperationsData {
  alerts: OpsAlertDetail[];
  network?: OpsNetworkFacility[];
  census_24h?: OpsSeriesPoint[];
  occupancy_7d?: OpsSeriesPoint[];
  flow?: OpsFlowStage[];
  ed?: OpsEdSnapshot;
  wards?: OpsWardOccupancy[];
  forecast?: OpsCapacityForecast;
  ot?: OpsOtSummary;
  service_lines?: OpsServiceLines;
  finance?: OpsFinancePulse;
}

export interface GrievanceRequest {
  name: string;
  email: string;
  subject: string;
  description: string;
}

export type GrievanceStatus = "open" | "in_progress" | "resolved" | "closed";

export interface GrievanceItem {
  id: string;
  name: string;
  email: string;
  subject: string;
  description: string;
  status: GrievanceStatus;
  created_at: string;
  updated_at: string;
}

export interface SearchResult {
  type: "doctor" | "specialty" | "hospital";
  id: string;
  title: string;
  subtitle: string;
  url: string;
}

// ── Doctor notifications ──────────────────────────────────────────────────────

export type DoctorNotificationType =
  | "COUNTERSIGN_NEEDED"
  | "QUEUE_ARRIVAL"
  | "DISCHARGE_PENDING";

export interface DoctorNotification {
  id: string;
  type: DoctorNotificationType;
  title: string;
  body: string;
  is_read: boolean;
  created_at: string;
  /** Optional — links the notification to a patient/admission */
  patient_id: string | null;
  patient_name: string | null;
  admission_id: string | null;
  /** Deep-link the bell click routes to */
  action_url: string | null;
}

// ── Clinical templates ────────────────────────────────────────────────────────

export type TemplateSpecialty =
  | "GENERAL"
  | "CARDIOLOGY"
  | "GENERAL_MEDICINE"
  | "ORTHOPAEDICS"
  | "PAEDIATRICS"
  | "OBSTETRICS"
  | "NEUROLOGY"
  | "GASTROENTEROLOGY"
  | "PULMONOLOGY"
  | "ENDOCRINOLOGY"
  | "NEPHROLOGY"
  | "ONCOLOGY"
  | "OPHTHALMOLOGY"
  | "ENT"
  | "DERMATOLOGY"
  | "PSYCHIATRY"
  | "EMERGENCY";

export interface ClinicalTemplate {
  id: string;
  name: string;
  specialty: TemplateSpecialty;
  description: string;
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
}

// ── Lab Reports (Patient Portal) ─────────────────────────────────────────────

export interface LabResultItem {
  id: string;
  loinc_code: string | null;
  test_name_en: string;
  test_name_hi: string | null;
  value: number;
  unit: string;
  reference_min: number | null;
  reference_max: number | null;
  status: "normal" | "low" | "high" | "critical";
  method: string | null;
}

export interface LabReportSummaryData {
  id: string;
  summary_en: string;
  summary_hi: string | null;
  generated_at: string;
}

export interface LabReportListItem {
  id: string;
  panel_name: string;
  panel_name_hi: string | null;
  status: "processing" | "results_entered" | "released" | "viewed";
  report_date: string;
  has_critical: boolean;
  released_at: string | null;
  ordered_by_name: string | null;
  hospital_name: string | null;
}

export interface LabReportDetail extends LabReportListItem {
  patient_id: string;
  result_items: LabResultItem[];
  summary: LabReportSummaryData | null;
}

export interface LabTrendingPoint {
  date: string;
  value: number;
  status: string;
}

export interface LabTrendingResponse {
  test_name_en: string;
  test_name_hi: string | null;
  loinc_code: string;
  unit: string;
  reference_min: number | null;
  reference_max: number | null;
  data_points: LabTrendingPoint[];
}

export const labReportsApi = {
  list: (patientId: string, status?: string) =>
    get<LabReportListItem[]>(
      `/lab-reports/patient/${patientId}${status ? `?status=${status}` : ""}`
    ),
  detail: (reportId: string) => get<LabReportDetail>(`/lab-reports/${reportId}`),
  markViewed: (reportId: string) =>
    post<void>(`/lab-reports/${reportId}/viewed`, {}),
  trending: (patientId: string, loincCode: string) =>
    get<LabTrendingResponse>(
      `/lab-reports/patient/${patientId}/trending?loinc_code=${encodeURIComponent(loincCode)}`
    ),
  // Live tracker — in-flight lab orders (collection → ready) for the patient.
  patientOrders: (patientId: string) =>
    get<LabPatientTrackerOrder[]>(`/lab-reports/patient/${patientId}/orders`),
};

// ── Lab & Pathology portal (staff ops — L1) ─────────────────────────────────

export interface LabTestCatalogItem {
  id: string;
  code: string;
  loinc_code: string | null;
  name_en: string;
  name_hi: string | null;
  department: string;
  specimen_type: string | null;
  container_type: string | null;
  unit: string | null;
  tat_minutes: number;
  is_panel: boolean;
  requires_fasting: boolean;
  price_paise: number | null;
}

export interface LabOrderItemOut {
  id: string;
  test_id: string;
  test_code: string;
  test_name_en: string;
  test_name_hi: string | null;
  department: string;
  status: string;
  sla_target_seconds: number;
  queued_at: string | null;
  collected_at: string | null;
  received_at: string | null;
  result_at: string | null;
  validated_at: string | null;
  released_at: string | null;
  tat_seconds: number | null;
  referred_to: string | null;
  report_id: string | null;
}

export interface LabSpecimenOut {
  id: string;
  barcode: string;
  accession_number: string | null;
  container_type: string | null;
  collection_site: string | null;
  status: string;
  rejection_reason: string | null;
  collected_at: string | null;
  received_at: string | null;
}

export interface LabOrderDetail {
  id: string;
  patient_id: string;
  patient_name: string | null;
  priority: string;
  status: string;
  clinical_notes: string | null;
  fasting_confirmed: boolean;
  collection_type: string;
  home_address: string | null;
  scheduled_at: string | null;
  ordered_by_name: string | null;
  hospital_name: string | null;
  account_id: string | null;
  created_at: string | null;
  items: LabOrderItemOut[];
  specimens: LabSpecimenOut[];
}

export interface LabHomeCollectionItem {
  id: string;
  patient_name: string | null;
  priority: string;
  status: string;
  home_address: string | null;
  scheduled_at: string | null;
  created_at: string | null;
}

export interface LabOrderListItem {
  id: string;
  patient_name: string | null;
  priority: string;
  status: string;
  test_count: number;
  created_at: string | null;
}

export interface LabAnalyteField {
  test_id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  loinc_code: string | null;
  unit: string | null;
  ref_low: number | null;
  ref_high: number | null;
  critical_low: number | null;
  critical_high: number | null;
  method: string | null;
}

export interface LabResultEntryForm {
  order_item_id: string;
  test_name_en: string;
  test_name_hi: string | null;
  is_panel: boolean;
  status: string;
  patient_name: string | null;
  patient_age: number | null;
  patient_sex: string;
  analytes: LabAnalyteField[];
}

export interface LabResultItemOut {
  id: string;
  loinc_code: string | null;
  test_name_en: string;
  test_name_hi: string | null;
  value: number;
  unit: string;
  reference_min: number | null;
  reference_max: number | null;
  status: string;
  method: string | null;
}

export interface LabReportStaffDetail {
  id: string;
  order_id: string | null;
  order_item_id: string | null;
  patient_id: string;
  patient_name: string | null;
  panel_name: string;
  panel_name_hi: string | null;
  status: string;
  report_date: string;
  has_critical: boolean;
  accession_number: string | null;
  hospital_name: string | null;
  validated_by_name: string | null;
  validated_at: string | null;
  released_at: string | null;
  tat_seconds: number | null;
  autoverified: boolean;
  ai_enriched: boolean;
  summary_en: string | null;
  summary_hi: string | null;
  items: LabResultItemOut[];
}

export interface LabPendingValidationItem {
  report_id: string;
  panel_name: string;
  patient_name: string | null;
  has_critical: boolean;
  report_date: string;
  accession_number: string | null;
}

export interface LabCreateOrderRequest {
  patient_id: string;
  test_ids: string[];
  priority?: string;
  ordered_by?: string | null;
  encounter_id?: string | null;
  hospital_id?: string | null;
  account_id?: string | null;
  clinical_notes?: string | null;
}

export interface LabEnterResultsRequest {
  results: { test_id: string; value: number; method?: string | null }[];
  report_date?: string | null;
}

export interface LabValidateRequest {
  action: "accept" | "reject";
  validated_by?: string | null;
  summary_en?: string | null;
  summary_hi?: string | null;
  reason?: string | null;
}

export interface LabPatientTrackerItem {
  test_name_en: string;
  test_name_hi: string | null;
  status: string;
}

export interface LabPatientTrackerOrder {
  id: string;
  priority: string;
  status: string;
  step: number;
  total_steps: number;
  created_at: string | null;
  hospital_name: string | null;
  tests: LabPatientTrackerItem[];
}

export interface LabAuditEntry {
  id: string;
  timestamp: string;
  user_id: string | null;
  user_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
}

export interface LabAuditPage {
  rows: LabAuditEntry[];
  total: number;
  page: number;
  size: number;
}

export interface LabInterpretationDraft {
  summary_en: string;
  summary_hi: string;
  ai_enriched: boolean;
}

export interface LabAnalyzerIngestResponse {
  analyzer_result_id: string;
  status: string;
  result_count: number;
  matched_order_id: string | null;
  report_ids: string[];
  message: string | null;
}

export interface LabMetrics {
  pending_collection: number;
  in_lab: number;
  awaiting_signout: number;
  released_today: number;
  avg_tat_minutes: number;
  sla_breaches: number;
}

export interface LabDisplayReadyItem {
  accession_number: string;
  panel_name: string;
  released_at: string | null;
}

export interface LabDisplayBoard {
  ready: LabDisplayReadyItem[];
  in_lab: number;
  awaiting_signout: number;
  released_today: number;
}

export interface LabQcMaterial {
  id: string;
  name: string;
  level: string;
  test_id: string;
  test_name: string | null;
  lot_number: string | null;
  target_mean: number;
  target_sd: number;
  unit: string | null;
  latest_status: string | null;
  latest_run_at: string | null;
}

export interface LabQcRunResult {
  id: string;
  material_id: string;
  measured_value: number;
  z_score: number;
  status: string;
  westgard_flags: string[];
  run_at: string | null;
}

export interface LabLjPoint {
  run_at: string | null;
  value: number;
  z_score: number;
  status: string;
  westgard_flags: string[];
}

export interface LabLeveyJennings {
  material_id: string;
  name: string;
  level: string;
  unit: string | null;
  target_mean: number;
  target_sd: number;
  points: LabLjPoint[];
}

export interface LabReagentLot {
  id: string;
  name: string;
  lot_number: string;
  vendor: string | null;
  test_id: string | null;
  test_name: string | null;
  unit: string | null;
  quantity_on_hand: number;
  reorder_level: number;
  received_date: string | null;
  expiry_date: string | null;
  status: string;
}

export interface LabHistopathCase {
  id: string;
  patient_id: string;
  patient_name: string | null;
  accession_number: string | null;
  specimen_type: string;
  clinical_history: string | null;
  gross_description: string | null;
  microscopic_description: string | null;
  diagnosis: string | null;
  status: string;
  pathologist_name: string | null;
  reported_at: string | null;
  created_at: string | null;
}

export const labApi = {
  dischargeClearances: () =>
    get<IpdDischargeClearanceQueueItem[]>("/lab/discharge-clearances"),
  catalog: (params?: { department?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return get<LabTestCatalogItem[]>(`/lab/catalog${suffix}`);
  },
  listOrders: (params?: { hospital_id?: string; status?: string; page?: number; size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.status) qs.set("status", params.status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return get<LabOrderListItem[]>(`/lab/orders${suffix}`);
  },
  getOrder: (orderId: string) => get<LabOrderDetail>(`/lab/orders/${orderId}`),
  createOrder: (body: LabCreateOrderRequest) =>
    post<LabOrderDetail>(`/lab/orders`, body),
  collect: (
    orderId: string,
    body: { barcode: string; container_type?: string | null; collection_site?: string | null; fasting_confirmed?: boolean | null },
  ) => post<LabOrderDetail>(`/lab/orders/${orderId}/collect`, body),
  accession: (body: { barcode?: string | null; specimen_id?: string | null }) =>
    post<LabOrderDetail>(`/lab/specimens/accession`, body),
  rejectSpecimen: (specimenId: string, reason: string) =>
    post<LabOrderDetail>(`/lab/specimens/${specimenId}/reject`, { reason }),
  resultForm: (orderItemId: string) =>
    get<LabResultEntryForm>(`/lab/order-items/${orderItemId}/result-form`),
  enterResults: (orderItemId: string, body: LabEnterResultsRequest) =>
    post<LabReportStaffDetail>(`/lab/order-items/${orderItemId}/results`, body),
  validations: (hospitalId?: string) =>
    get<LabPendingValidationItem[]>(
      `/lab/validations${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
    ),
  validationDetail: (reportId: string) =>
    get<LabReportStaffDetail>(`/lab/reports/${reportId}/validation`),
  validate: (reportId: string, body: LabValidateRequest) =>
    post<LabReportStaffDetail | null>(`/lab/reports/${reportId}/validate`, body),
  audit: (params?: { user_id?: string; entity_id?: string; page?: number; size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.user_id) qs.set("user_id", params.user_id);
    if (params?.entity_id) qs.set("entity_id", params.entity_id);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return get<LabAuditPage>(`/lab/audit${suffix}`);
  },
  // L2-C — AI interpretation draft (HITL; not persisted server-side).
  interpret: (reportId: string) =>
    post<LabInterpretationDraft>(`/lab/reports/${reportId}/interpret`, {}),
  // L2-A — run the offline analyzer simulator over an accessioned order.
  simulate: (orderId: string, body: { mode?: string; autoverify?: boolean }) =>
    post<LabAnalyzerIngestResponse>(`/lab/orders/${orderId}/simulate`, body),
  // L2-D — dashboard metrics + public display board.
  metrics: (hospitalId?: string) =>
    get<LabMetrics>(`/lab/metrics${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  display: (hospitalId?: string) =>
    get<LabDisplayBoard>(`/lab/display${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  // L3-A — quality control.
  qcMaterials: (hospitalId?: string) =>
    get<LabQcMaterial[]>(`/lab/qc/materials${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  qcRecordRun: (body: { material_id: string; measured_value: number; comment?: string }) =>
    post<LabQcRunResult>(`/lab/qc/runs`, body),
  qcChart: (materialId: string) =>
    get<LabLeveyJennings>(`/lab/qc/materials/${materialId}/chart`),
  // L3-B — reagent lots.
  reagents: (hospitalId?: string) =>
    get<LabReagentLot[]>(`/lab/reagents${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  reagentCreate: (body: {
    name: string; lot_number: string; vendor?: string | null; unit?: string | null;
    quantity_on_hand?: number; reorder_level?: number; expiry_date?: string | null;
  }) => post<LabReagentLot>(`/lab/reagents`, body),
  reagentAdjust: (lotId: string, delta: number) =>
    post<LabReagentLot>(`/lab/reagents/${lotId}/adjust`, { delta }),
  // L3-C — home collection + referral / send-out.
  homeCollections: (hospitalId?: string) =>
    get<LabHomeCollectionItem[]>(`/lab/home-collections${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  scheduleHomeCollection: (orderId: string, body: { home_address: string; scheduled_at?: string | null }) =>
    post<LabOrderDetail>(`/lab/orders/${orderId}/home-collection`, body),
  referItem: (orderItemId: string, externalLab: string) =>
    post<LabOrderDetail>(`/lab/order-items/${orderItemId}/refer`, { external_lab: externalLab }),
  // L3-E — histopathology / cytology.
  histopath: (caseStatus?: string) =>
    get<LabHistopathCase[]>(`/lab/histopath${caseStatus ? `?status=${caseStatus}` : ""}`),
  histopathGet: (caseId: string) => get<LabHistopathCase>(`/lab/histopath/${caseId}`),
  histopathCreate: (body: {
    patient_id: string; specimen_type: string; clinical_history?: string | null;
    hospital_id?: string | null;
  }) => post<LabHistopathCase>(`/lab/histopath`, body),
  histopathUpdate: (caseId: string, body: {
    gross_description?: string | null; microscopic_description?: string | null;
    diagnosis?: string | null; status?: string | null;
  }) => patch<LabHistopathCase>(`/lab/histopath/${caseId}`, body),
  histopathReport: (caseId: string, pathologistId?: string | null) =>
    post<LabHistopathCase>(`/lab/histopath/${caseId}/report`, { pathologist_id: pathologistId ?? null }),
};

// ── Prescriptions (Patient Portal) ──────────────────────────────────────────

export interface PrescriptionItemDetail {
  id: string;
  drug_name: string;
  generic_name: string | null;
  dosage: string;
  frequency: string;
  duration_days: number | null;
  route: string | null;
  with_food: boolean;
  instructions_en: string | null;
  instructions_hi: string | null;
}

export interface FulfillmentSummary {
  id: string;
  status: "pending" | "dispensing" | "ready" | "collected";
  dispensed_at: string | null;
  collected_at: string | null;
}

export interface RefillRequestSummary {
  id: string;
  status: "pending" | "approved" | "rejected";
  requested_at: string;
  reviewed_at: string | null;
  rejection_reason: string | null;
}

export interface PrescriptionListItem {
  id: string;
  status: "draft" | "active" | "expired" | "cancelled";
  prescribed_at: string;
  valid_until: string | null;
  refills_remaining: number;
  doctor_name: string | null;
  hospital_name: string | null;
  item_count: number;
  fulfillment_status: string | null;
  notes: string | null;
}

export interface PrescriptionDetail extends PrescriptionListItem {
  patient_id: string;
  items: PrescriptionItemDetail[];
  fulfillments: FulfillmentSummary[];
  refill_requests: RefillRequestSummary[];
}

export const patientPrescriptionsApi = {
  list: (patientId: string, status?: string) =>
    get<PrescriptionListItem[]>(
      `/prescriptions/patient/${patientId}${status ? `?status=${status}` : ""}`
    ),
  detail: (prescriptionId: string) =>
    get<PrescriptionDetail>(`/prescriptions/${prescriptionId}`),
  requestRefill: (prescriptionId: string, patientId: string) =>
    post<RefillRequestSummary>(
      `/prescriptions/${prescriptionId}/refill-request?patient_id=${patientId}`,
      {}
    ),
};

// ── Billing (Patient Portal) ────────────────────────────────────────────────
// NOTE: every money field below is integer **paise** (1 rupee = 100 paise) —
// the E1 billing invariant. Render with `formatINR()` at the UI edge.

export interface InvoiceLineItemData {
  id: string;
  description: string;
  description_hi: string | null;
  category: "consultation" | "lab" | "pharmacy" | "procedure" | "room" | "other";
  quantity: number;
  unit_price: number;
  total: number;
}

export interface PaymentData {
  id: string;
  amount: number;
  method: "cash" | "card" | "upi" | "insurance";
  reference_no: string | null;
  receipt_no: string | null;
  paid_at: string;
}

export interface InvoiceListItem {
  id: string;
  status: "unpaid" | "partial" | "paid";
  invoice_date: string;
  invoice_number: string | null;
  total: number;
  amount_paid: number;
  due_date: string | null;
  hospital_name: string | null;
}

export interface InvoiceDetail extends InvoiceListItem {
  patient_id: string;
  subtotal: number;
  discount: number;
  tax: number;
  line_items: InvoiceLineItemData[];
  payments: PaymentData[];
}

export interface BillingSummary {
  total_billed: number;
  total_paid: number;
  outstanding: number;
  unpaid_count: number;
  invoice_count: number;
}

export const billingApi = {
  list: (patientId: string, status?: string) =>
    get<InvoiceListItem[]>(
      `/billing/patient/${patientId}${status ? `?status=${status}` : ""}`
    ),
  detail: (invoiceId: string) => get<InvoiceDetail>(`/billing/${invoiceId}`),
  summary: (patientId: string) =>
    get<BillingSummary>(`/billing/patient/${patientId}/summary`),
};

// ── Notifications (Patient Portal) ──────────────────────────────────────────

export interface NotificationItem {
  id: string;
  event_type: string;
  channel: string;
  title_en: string;
  title_hi: string | null;
  message_en: string;
  message_hi: string | null;
  status: string;
  sent_at: string | null;
  read_at: string | null;
  action_url: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface NotificationListResponse {
  notifications: NotificationItem[];
  unread_count: number;
  total: number;
}

export const notificationsApi = {
  list: (userId: string, read?: boolean) =>
    get<NotificationListResponse>(
      `/notifications/${userId}${read !== undefined ? `?read=${read}` : ""}`
    ),
  unreadCount: (userId: string) =>
    get<{ unread_count: number }>(`/notifications/${userId}/unread-count`),
  markRead: (notificationId: string, userId: string) =>
    post<void>(`/notifications/${notificationId}/read?user_id=${userId}`, {}),
  markAllRead: (userId: string) =>
    post<void>(`/notifications/${userId}/read-all`, {}),
};

// ── Pharmacy Portal ─────────────────────────────────────────────────────────

export interface PharmacyQueueItem {
  id: string;
  prescription_id: string;
  patient_id: string;
  patient_name: string | null;
  status: string;
  dispensed_at: string | null;
  collected_at: string | null;
  doctor_name: string | null;
  prescribed_at: string;
}

export const pharmacyPortalApi = {
  queue: (hospitalId?: string, status?: string) => {
    const params = new URLSearchParams();
    if (hospitalId) params.set("hospital_id", hospitalId);
    if (status) params.set("status", status);
    const qs = params.toString();
    return get<PharmacyQueueItem[]>(`/pharmacy/queue${qs ? `?${qs}` : ""}`);
  },
  updateFulfillment: (fulfillmentId: string, newStatus: string) =>
    patch<void>(`/pharmacy/fulfillments/${fulfillmentId}/status`, {
      new_status: newStatus,
    }),
  dischargeClearances: () =>
    get<IpdDischargeClearanceQueueItem[]>("/pharmacy/discharge-clearances"),
};

// ── Pharmacy MVP — 3-lane queue, dispensing, invoice, token, tracking ─────
//
// Wire format matches backend/app/schemas/pharmacy.py. Keep types in sync
// when the backend schemas change. Money fields are floats in rupees;
// time deltas are seconds (int).

export type PharmacyLaneCode = "p1" | "p2" | "p3";

export interface PharmacyOrderCard {
  fulfillment_id: string;
  prescription_id: string;
  patient_name: string;
  doctor_name: string | null;
  hospital_name: string | null;
  lane: PharmacyLaneCode;
  is_emergency: boolean;
  priority_score: number;
  status: string;                  // FulfillmentStatus value
  validation_status: string;       // ValidationStatus value
  item_count: number;
  elapsed_seconds: number;
  sla_target_seconds: number;
  sla_breached: boolean;
  patient_flags: string[];
  flagged_reason: string | null;
  queued_at: string | null;
}

export interface PharmacyLaneBucket {
  lane: PharmacyLaneCode;
  label_en: string;
  label_hi: string;
  sla_target_seconds: number;
  color_hex: string;
  orders: PharmacyOrderCard[];
}

export interface PharmacyLaneQueue {
  p1: PharmacyLaneBucket;
  p2: PharmacyLaneBucket;
  p3: PharmacyLaneBucket;
  has_emergency: boolean;
  polled_at: string;
}

export interface PharmacyOrderItem {
  item_id: string;
  drug_id: string | null;
  drug_code: string | null;
  drug_name: string;
  generic_name: string | null;
  strength: string;
  form: string;
  dosage: string;
  frequency: string;
  duration_days: number | null;
  quantity: number;
  mrp_paise: number;
  batch_id: string | null;
  batch_number: string | null;
  batch_expiry: string | null;
  batch_quantity_available: number | null;
  near_expiry: boolean;
  verified: boolean;
  verified_at: string | null;
}

export interface PharmacyOrderDetail {
  fulfillment_id: string;
  prescription_id: string;
  patient_id: string;
  patient_name: string;
  doctor_name: string | null;
  hospital_id: string | null;
  hospital_name: string | null;
  lane: PharmacyLaneCode;
  is_emergency: boolean;
  status: string;
  validation_status: string;
  validation_findings: Array<Record<string, unknown>>;
  flagged_reason: string | null;
  senior_review_required: boolean;
  queued_at: string | null;
  picked_at: string | null;
  sla_target_seconds: number;
  items: PharmacyOrderItem[];
}

export interface PharmacyVerifyItemRequest {
  item_id: string;
  barcode?: string;
  drug_code?: string;
  batch_id_override?: string;
}

export interface PharmacyVerifyItemResponse {
  matched: boolean;
  message_en: string | null;
  message_hi: string | null;
  item: PharmacyOrderItem | null;
}

// Pharmacy invoice money fields are integer **paise** (E1 invariant).
export interface PharmacyInvoiceLine {
  description: string;
  quantity: number;
  unit_price: number;  // paise
  discount: number;    // paise
  tax: number;         // paise
  total: number;       // paise
}

export interface PharmacyInvoicePreview {
  invoice_id: string;
  invoice_number: string;
  subtotal: number;
  discount: number;
  tax: number;
  total: number;
  line_items: PharmacyInvoiceLine[];
}

export interface PharmacyTokenPreview {
  token_id: string;
  token_code: string;
  counter_label_en: string;
  counter_label_hi: string | null;
  daily_sequence: number;
}

export interface PharmacyCompleteOrderResponse {
  fulfillment_id: string;
  status: string;
  ready_at: string;
  invoice: PharmacyInvoicePreview;
  token: PharmacyTokenPreview;
}

export interface PharmacyTrackingEvent {
  step: "received" | "validated" | "preparing" | "ready" | "delivered";
  label_en: string;
  label_hi: string;
  timestamp: string | null;
  is_current: boolean;
  is_complete: boolean;
}

export interface PharmacyPatientTracking {
  fulfillment_id: string;
  status: string;
  is_emergency: boolean;
  item_summaries: string[];
  timeline: PharmacyTrackingEvent[];
  eta_minutes: number | null;
  token_code: string | null;
  counter_label_en: string | null;
  counter_label_hi: string | null;
  invoice_total: number | null;  // paise
  invoice_id: string | null;
}

export interface PharmacyCounter {
  id: string;
  hospital_id: string;
  lane: PharmacyLaneCode;
  counter_number: number;
  label_en: string;
  label_hi: string | null;
}

// ── B3 — validation + emergency fast-track ────────────────────────────────

export type PharmacyValidationStep =
  | "schema"
  | "drug_master"
  | "safe_quantity"
  | "duplicate"
  | "drug_interaction"
  | "patient";

export type PharmacyValidationResult = "pass" | "warn" | "fail";

export interface PharmacyValidationFinding {
  step: PharmacyValidationStep;
  result: PharmacyValidationResult;
  title_en: string;
  title_hi: string;
  message_en: string;
  message_hi: string;
  severity: "low" | "moderate" | "high" | "critical" | null;
}

export interface PharmacyValidationRun {
  fulfillment_id: string;
  validation_status: "passed" | "warned" | "flagged" | "invalid";
  senior_review_required: boolean;
  flagged_reason: string | null;
  findings: PharmacyValidationFinding[];
}

export interface PharmacyEmergencyItem {
  drug_code: string;
  quantity: number;
  dosage?: string;
  frequency?: string;
  duration_days?: number;
  instructions?: string;
}

export interface PharmacyEmergencyRequest {
  patient_id: string;
  hospital_id: string;
  doctor_id?: string;
  note?: string;
  items: PharmacyEmergencyItem[];
}

export const pharmacyMvpApi = {
  /** 3-lane queue payload — poll every 5s from the dashboard. */
  laneQueue: (hospitalId?: string) => {
    const qs = hospitalId ? `?hospital_id=${hospitalId}` : "";
    return get<PharmacyLaneQueue>(`/pharmacy/queue/lanes${qs}`);
  },
  /** Full order detail with FEFO-picked batch per item. */
  orderDetail: (fulfillmentId: string) =>
    get<PharmacyOrderDetail>(`/pharmacy/orders/${fulfillmentId}`),
  /** Pharmacist picks the order; transitions to in_preparation. */
  pickOrder: (fulfillmentId: string) =>
    post<PharmacyOrderDetail>(`/pharmacy/orders/${fulfillmentId}/pick`, {}),
  /** Verify a scanned/typed code against one item's expected drug. */
  verifyItem: (fulfillmentId: string, body: PharmacyVerifyItemRequest) =>
    post<PharmacyVerifyItemResponse>(
      `/pharmacy/orders/${fulfillmentId}/verify-item`,
      body,
    ),
  /** Finalise — stock decrement, invoice + token returned. */
  completeOrder: (fulfillmentId: string) =>
    post<PharmacyCompleteOrderResponse>(
      `/pharmacy/orders/${fulfillmentId}/complete`,
      {},
    ),
  /** Cancel with a reason; rolls back FEFO reservations. */
  cancelOrder: (fulfillmentId: string, reason: string) =>
    post<void>(`/pharmacy/orders/${fulfillmentId}/cancel`, { reason }),
  /** Patient-facing tracking — open-access by UUID. Poll every 5s. */
  tracking: (fulfillmentId: string) =>
    get<PharmacyPatientTracking>(`/pharmacy/orders/${fulfillmentId}/tracking`),
  /** Active counters at a hospital — used by the counter-display page (B3). */
  counters: (hospitalId?: string) => {
    const qs = hospitalId ? `?hospital_id=${hospitalId}` : "";
    return get<PharmacyCounter[]>(`/pharmacy/counters${qs}`);
  },
  /** Re-run the 6-step validation pipeline on demand. */
  runValidation: (fulfillmentId: string) =>
    post<PharmacyValidationRun>(`/pharmacy/orders/${fulfillmentId}/validate`, {}),
  /** Create a P1 emergency fast-track order — fires the red banner. */
  createEmergency: (body: PharmacyEmergencyRequest) =>
    post<PharmacyOrderDetail>(`/pharmacy/orders/emergency`, body),
  /** Patient picker for the emergency-order modal. */
  lookupPatients: (q?: string, limit = 12) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    params.set("limit", String(limit));
    return get<PharmacyPatientLookup[]>(`/pharmacy/lookup/patients?${params}`);
  },
  /** Drug picker for the emergency-order modal. */
  lookupDrugs: (q?: string, limit = 20) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    params.set("limit", String(limit));
    return get<PharmacyDrugLookup[]>(`/pharmacy/lookup/drugs?${params}`);
  },
};

export interface PharmacyPatientLookup {
  id: string;
  full_name: string;
  mobile: string | null;
  patient_flags: string[];
}

export interface PharmacyDrugLookup {
  id: string;
  drug_code: string;
  name_en: string;
  name_hi: string | null;
  generic_name: string;
  strength: string;
  form: string;
}

// ── B4 — Inventory / Substitution / Counter Display / Audit ───────────────

export interface PharmacyInventorySummary {
  sku_count: number;
  low_stock: number;
  near_expiry: number;
  out_of_stock: number;
  pending_purchase_requests: number;
}

export type PharmacyAlertKind = "out_of_stock" | "near_expiry" | "low_stock";

export interface PharmacyInventoryAlert {
  kind: PharmacyAlertKind;
  drug_id: string;
  drug_code: string;
  name_en: string;
  name_hi: string | null;
  strength: string;
  available_qty: number;
  reorder_point: number;
  expiry_date: string | null;
  days_to_expiry?: number;
  batch_number: string | null;
  actions: string[];
}

export interface PharmacyInventoryRow {
  drug_id: string;
  drug_code: string;
  name_en: string;
  name_hi: string | null;
  generic_name: string;
  strength: string;
  form: string;
  available_qty: number;
  reserved_qty: number;
  reorder_point: number;
  earliest_expiry: string | null;
  status: "ok" | "low" | "expiring" | "out_of_stock";
}

export interface PharmacySubstitutionSuggestion {
  drug_id: string;
  drug_code: string;
  name_en: string;
  name_hi: string | null;
  generic_name: string;
  brand_name: string | null;
  strength: string;
  available_qty: number;
  covers_required_qty: boolean;
  mrp_paise: number;
  price_delta_inr: number;
  sub_type: "generic" | "therapeutic" | "brand";
  bioequivalent: boolean;
  doctor_review_required: boolean;
}

export interface PharmacySubstitutionDetail {
  id: string;
  fulfillment_id: string;
  prescription_item_id: string | null;
  original_drug_id: string;
  substitute_drug_id: string;
  original_drug_name: string | null;
  substitute_drug_name: string | null;
  sub_type: string;
  status: string;
  reason: string | null;
  doctor_review_required: boolean;
  proposed_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string | null;
}

export interface PharmacyProposeSubstitutionRequest {
  prescription_item_id: string;
  substitute_drug_id: string;
  reason?: string;
}

export interface PharmacyPurchaseRequestCreate {
  drug_id: string;
  hospital_id: string;
  quantity_requested: number;
  reason?: string;
}

export interface PharmacyPurchaseRequestDetail {
  id: string;
  drug_id: string;
  drug_code: string;
  drug_name_en: string;
  drug_name_hi: string | null;
  hospital_id: string;
  quantity_requested: number;
  trigger: string;
  status: string;
  reason: string | null;
  notes: string | null;
  raised_at: string;
  raised_by: string | null;
  approved_at: string | null;
  approved_by: string | null;
}

export interface PharmacyCounterDisplayCounter {
  counter_id: string;
  counter_number: number;
  lane: string;
  label_en: string;
  label_hi: string | null;
  now_calling: string | null;
  waiting: string[];
  recently_served: string[];
}

export interface PharmacyCounterDisplayResponse {
  polled_at: string;
  counters: PharmacyCounterDisplayCounter[];
}

export interface PharmacyAuditEntry {
  id: string;
  timestamp: string;
  user_id: string | null;
  user_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
}

export interface PharmacyAuditPage {
  rows: PharmacyAuditEntry[];
  total: number;
  page: number;
  size: number;
}

export const pharmacyMvpInventoryApi = {
  summary: (hospitalId?: string) => {
    const qs = hospitalId ? `?hospital_id=${hospitalId}` : "";
    return get<PharmacyInventorySummary>(`/pharmacy/inventory/summary${qs}`);
  },
  alerts: (hospitalId?: string, limit = 30) => {
    const params = new URLSearchParams();
    if (hospitalId) params.set("hospital_id", hospitalId);
    params.set("limit", String(limit));
    return get<PharmacyInventoryAlert[]>(`/pharmacy/inventory/alerts?${params}`);
  },
  search: (q?: string, hospitalId?: string, limit = 50) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (hospitalId) params.set("hospital_id", hospitalId);
    params.set("limit", String(limit));
    return get<PharmacyInventoryRow[]>(`/pharmacy/inventory/search?${params}`);
  },
  raisePurchaseRequest: (body: PharmacyPurchaseRequestCreate) =>
    post<PharmacyPurchaseRequestDetail>(`/pharmacy/purchase-requests`, body),
  listPurchaseRequests: (hospitalId?: string, status?: string) => {
    const params = new URLSearchParams();
    if (hospitalId) params.set("hospital_id", hospitalId);
    if (status) params.set("status", status);
    const qs = params.toString();
    return get<PharmacyPurchaseRequestDetail[]>(
      `/pharmacy/purchase-requests${qs ? `?${qs}` : ""}`,
    );
  },
};

export const pharmacyMvpSubstitutionApi = {
  suggest: (fulfillmentId: string, drugId: string, requiredQty = 1) => {
    const params = new URLSearchParams();
    params.set("drug_id", drugId);
    params.set("required_qty", String(requiredQty));
    return get<PharmacySubstitutionSuggestion[]>(
      `/pharmacy/orders/${fulfillmentId}/substitutions/suggest?${params}`,
    );
  },
  propose: (fulfillmentId: string, body: PharmacyProposeSubstitutionRequest) =>
    post<PharmacySubstitutionDetail>(
      `/pharmacy/orders/${fulfillmentId}/substitutions`, body,
    ),
  approve: (substitutionId: string) =>
    post<PharmacySubstitutionDetail>(
      `/pharmacy/substitutions/${substitutionId}/approve`, {},
    ),
  reject: (substitutionId: string) =>
    post<PharmacySubstitutionDetail>(
      `/pharmacy/substitutions/${substitutionId}/reject`, {},
    ),
};

export const pharmacyMvpDisplayApi = {
  counters: (hospitalId?: string) => {
    const qs = hospitalId ? `?hospital_id=${hospitalId}` : "";
    return get<PharmacyCounterDisplayResponse>(`/pharmacy/counter-display${qs}`);
  },
};

export const pharmacyMvpAuditApi = {
  list: (params: {
    user_id?: string;
    entity_id?: string;
    action_prefix?: string;
    page?: number;
    size?: number;
  } = {}) => {
    const q = new URLSearchParams();
    if (params.user_id) q.set("user_id", params.user_id);
    if (params.entity_id) q.set("entity_id", params.entity_id);
    if (params.action_prefix) q.set("action_prefix", params.action_prefix);
    if (params.page) q.set("page", String(params.page));
    if (params.size) q.set("size", String(params.size));
    return get<PharmacyAuditPage>(`/pharmacy/audit?${q}`);
  },
};

// ── Nurse Portal ───────────────────────────────────────────────────────────

export interface NurseWardPatient {
  id: string;
  patient_id: string;
  patient_name: string;
  age: number;
  gender: string;
  bed: string;
  ward: string;
  admitted_at: string;
  diagnosis: string;
  doctor_name: string;
  last_vitals: {
    bp: string | null;
    hr: number | null;
    spo2: number | null;
    temp: number | null;
    recorded_at: string | null;
  } | null;
  vitals_overdue: boolean;
}

export interface NurseTask {
  id: string;
  patient_name: string;
  bed: string;
  ward: string;
  description: string;
  priority: "high" | "medium" | "low";
  status: "pending" | "in_progress" | "completed";
  due_at: string;
  completed_at: string | null;
}

export interface NurseDashboardData {
  patients_assigned: number;
  vitals_overdue: number;
  tasks_pending: number;
  discharges_ready: number;
  ward_patients: NurseWardPatient[];
  tasks: NurseTask[];
}

export interface NurseHandover {
  id: string;
  shift: string;
  ward_id: string | null;
  situation: string | null;
  background: string | null;
  assessment: string | null;
  recommendation: string | null;
  status: "draft" | "submitted" | "acknowledged";
  ai_assisted: boolean;
  submitted_at: string | null;
  acknowledged_at: string | null;
  created_at: string | null;
}

export interface HandoverDraft {
  situation: string | null;
  background: string | null;
  assessment: string | null;
  recommendation: string | null;
}

export interface MARAdministration {
  id: string;
  admission_id: string;
  patient_id: string;
  patient_name: string;
  bed: string;
  ward: string;
  drug_name: string;
  dose: string;
  route: string | null;
  scheduled_at: string;
  status: "due" | "given" | "held" | "missed";
  overdue: boolean;
  administered_at: string | null;
  reason: string | null;
  notes: string | null;
}

export interface CarePlanItem {
  id: string;
  admission_id: string;
  category: "goal" | "intervention" | "observation" | "education";
  description: string;
  status: "open" | "met" | "cancelled";
  met_at: string | null;
  created_at: string | null;
}

export interface IOEvent {
  id: string;
  admission_id: string;
  kind: "intake" | "output";
  event_type: string;
  volume_ml: number;
  recorded_at: string;
  notes: string | null;
}

export interface IOSummary {
  admission_id: string;
  date: string;
  intake_ml: number;
  output_ml: number;
  balance_ml: number;
  events: IOEvent[];
}

export interface ClinicalEscalation {
  id: string;
  admission_id: string;
  patient_id: string;
  patient_name: string;
  bed: string;
  ward: string;
  severity: "low" | "medium" | "high" | "critical";
  reason: string;
  vitals_summary: string | null;
  status: "open" | "acknowledged" | "resolved";
  acknowledged_at: string | null;
  created_at: string | null;
}

export const nurseApi = {
  dashboard: () => get<NurseDashboardData>("/nurse/dashboard"),
  recordVitals: (admissionId: string, vitals: Record<string, unknown>) =>
    post<void>(`/nurse/admissions/${admissionId}/vitals`, vitals),
  createTask: (body: Record<string, unknown>) => post<NurseTask>("/nurse/tasks", body),
  updateTask: (taskId: string, status: string) =>
    patch<void>(`/nurse/tasks/${taskId}`, { status }),
  listHandovers: (status?: string) =>
    get<NurseHandover[]>(`/nurse/handovers${status ? `?status=${status}` : ""}`),
  createHandover: (body: Record<string, unknown>) =>
    post<NurseHandover>("/nurse/handovers", body),
  aiDraftHandover: (body: Record<string, unknown>) =>
    post<HandoverDraft>("/nurse/handovers/ai-draft", body),
  handoverAction: (id: string, action: "submit" | "acknowledge") =>
    post<NurseHandover>(`/nurse/handovers/${id}/${action}`, {}),
  dueMeds: () => get<MARAdministration[]>("/nurse/mar"),
  recordAdministration: (id: string, body: Record<string, unknown>) =>
    post<MARAdministration>(`/nurse/mar/${id}`, body),
  carePlan: (admissionId: string) =>
    get<CarePlanItem[]>(`/nurse/admissions/${admissionId}/care-plan`),
  addCarePlanItem: (admissionId: string, body: Record<string, unknown>) =>
    post<CarePlanItem>(`/nurse/admissions/${admissionId}/care-plan`, body),
  updateCarePlanItem: (itemId: string, status: string) =>
    patch<CarePlanItem>(`/nurse/care-plan/${itemId}`, { status }),
  io: (admissionId: string) => get<IOSummary>(`/nurse/admissions/${admissionId}/io`),
  recordIO: (admissionId: string, body: Record<string, unknown>) =>
    post<IOSummary>(`/nurse/admissions/${admissionId}/io`, body),
  listEscalations: (status?: string) =>
    get<ClinicalEscalation[]>(`/nurse/escalations${status ? `?status=${status}` : ""}`),
  raiseEscalation: (admissionId: string, body: Record<string, unknown>) =>
    post<ClinicalEscalation>(`/nurse/admissions/${admissionId}/escalate`, body),
  acknowledgeEscalation: (id: string) =>
    post<ClinicalEscalation>(`/nurse/escalations/${id}/acknowledge`, {}),
};

// ── Billing config (Tariff master / Rate plans / Payers) — Epic E2 ──────────
// Admin/finance-gated. All *_paise fields are integer paise (E1 invariant) —
// render with `formatINR()`.

export type TariffCategory =
  | "consultation" | "procedure" | "lab" | "investigation" | "radiology"
  | "bed" | "ot" | "nursing" | "consumable" | "package" | "pharmacy"
  | "service" | "other";

export type PayerType = "self_pay" | "tpa" | "insurer" | "corporate" | "government";

export interface Tariff {
  id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  category: TariffCategory;
  base_price_paise: number;  // paise
  hsn_sac: string | null;
  gst_rate: number;          // percent
  is_taxable: boolean;
  is_active: boolean;
}

export interface TariffInput {
  code: string;
  name_en: string;
  name_hi?: string | null;
  category: TariffCategory;
  base_price_paise: number;  // paise
  hsn_sac?: string | null;
  gst_rate?: number;
  is_taxable?: boolean;
  is_active?: boolean;
}

export interface RatePlan {
  id: string;
  code: string;
  name: string;
  description: string | null;
  is_default: boolean;
  is_active: boolean;
}

export interface TariffRate {
  id: string;
  rate_plan_id: string;
  tariff_id: string;
  price_paise: number;       // paise
  effective_from: string;
  effective_to: string | null;
}

export interface Payer {
  id: string;
  code: string;
  type: PayerType;
  name: string;
  rate_plan_id: string | null;
  credit_terms_days: number | null;
  contact_person: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  is_active: boolean;
}

export interface PayerInput {
  code: string;
  type: PayerType;
  name: string;
  rate_plan_id?: string | null;
  credit_terms_days?: number | null;
  contact_person?: string | null;
  contact_phone?: string | null;
  contact_email?: string | null;
  is_active?: boolean;
}

export interface PriceQuote {
  tariff_id: string;
  tariff_code: string;
  name_en: string;
  rate_plan_id: string | null;
  unit_price_paise: number;  // paise
  gst_rate: number;
  is_taxable: boolean;
  gst_paise: number;         // paise
  total_paise: number;       // paise
}

export const billingConfigApi = {
  // Tariffs
  listTariffs: (params?: { category?: string; active?: boolean; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.category) qs.set("category", params.category);
    if (params?.active !== undefined) qs.set("active", String(params.active));
    if (params?.q) qs.set("q", params.q);
    const s = qs.toString();
    return get<Tariff[]>(`/billing/config/tariffs${s ? `?${s}` : ""}`);
  },
  createTariff: (body: TariffInput) => post<Tariff>("/billing/config/tariffs", body),
  updateTariff: (id: string, body: Partial<TariffInput>) =>
    patch<Tariff>(`/billing/config/tariffs/${id}`, body),
  quote: (id: string, ratePlanId?: string) =>
    get<PriceQuote>(
      `/billing/config/tariffs/${id}/quote${ratePlanId ? `?rate_plan_id=${ratePlanId}` : ""}`,
    ),
  // Rate plans
  listRatePlans: () => get<RatePlan[]>("/billing/config/rate-plans"),
  createRatePlan: (body: {
    code: string; name: string; description?: string | null;
    is_default?: boolean; is_active?: boolean;
  }) => post<RatePlan>("/billing/config/rate-plans", body),
  updateRatePlan: (id: string, body: Partial<{ name: string; description: string | null; is_default: boolean; is_active: boolean }>) =>
    patch<RatePlan>(`/billing/config/rate-plans/${id}`, body),
  listRates: (planId: string) =>
    get<TariffRate[]>(`/billing/config/rate-plans/${planId}/rates`),
  upsertRate: (planId: string, body: { tariff_id: string; price_paise: number; effective_from?: string; effective_to?: string | null }) =>
    put<TariffRate>(`/billing/config/rate-plans/${planId}/rates`, body),
  // Payers
  listPayers: (params?: { type?: string; active?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.type) qs.set("type", params.type);
    if (params?.active !== undefined) qs.set("active", String(params.active));
    const s = qs.toString();
    return get<Payer[]>(`/billing/config/payers${s ? `?${s}` : ""}`);
  },
  createPayer: (body: PayerInput) => post<Payer>("/billing/config/payers", body),
  updatePayer: (id: string, body: Partial<PayerInput>) =>
    patch<Payer>(`/billing/config/payers/${id}`, body),
};

// ── Billing portal (the staff billing desk) — Epic E4 ───────────────────────
// Admin/billing-staff-gated. All *_paise fields are integer paise (E1) —
// render with `formatINR()`.

export interface BillingAccountRow {
  account_id: string;
  account_number: string | null;
  patient_name: string | null;
  status: string;
  account_type: string;
  total_paise: number;
  paid_paise: number;
  advance_paise: number;
  balance_paise: number;
  created_at: string;
}

export interface BillingAccountSummary {
  account_id: string;
  account_number: string | null;
  status: string;
  account_type?: string;
  charges_paise: number;
  discount_paise: number;
  tax_paise: number;
  total_paise: number;
  paid_paise: number;
  advance_paise: number;
  balance_paise: number;
  charge_count: number;
}

export interface BillingCharge {
  id: string;
  description: string;
  category: string;
  source: string;
  quantity: number;
  unit_price_paise: number;
  discount_paise: number;
  gst_paise: number;
  total_paise: number;
  invoiced: boolean;
  posted_at: string;
}

export interface BillingPayment {
  id: string;
  amount_paise: number;
  method: string;
  reference_no: string | null;
  receipt_no: string | null;
  paid_at: string;
}

export interface BillingAccountDetail {
  account_id: string;
  account_number: string | null;
  patient_id: string;
  patient_name: string | null;
  payer_name: string | null;
  hospital_name: string | null;
  status: string;
  account_type: string;
  admitted_at: string | null;
  discharged_at: string | null;
  summary: BillingAccountSummary;
  charges: BillingCharge[];
  payments: BillingPayment[];
}

export interface TariffPick {
  id: string;
  code: string;
  name_en: string;
  category: string;
  base_price_paise: number;
  gst_rate: number;
  is_taxable: boolean;
}

export interface PackagePick {
  id: string;
  code: string;
  name_en: string;
  category: string;
  price_paise: number;
}

export interface PatientPick {
  id: string;
  name: string;
  phone: string | null;
}

export interface CollectReceipt {
  receipt_no: string;
  invoice_id: string;
  invoice_number: string | null;
  amount_paise: number;
  method: string;
  invoice_total_paise: number;
  invoice_paid_paise: number;
  balance_paise: number;
}

export interface BillingDashboardData {
  date: string;
  collected_paise: number;
  refunded_paise: number;
  net_paise: number;
  by_method: Record<string, number>;
  transaction_count: number;
  open_accounts: number;
  outstanding_paise: number;
  trend: { date: string; net_paise: number }[];
}

export interface DayCloseData {
  date: string;
  lines: { method: string; amount_paise: number; count: number }[];
  total_paise: number;
  transaction_count: number;
}

export interface AddChargeInput {
  description: string;
  category: string;
  quantity?: number;
  tariff_id?: string | null;
  unit_price_paise?: number | null;
  gst_rate?: number | null;
  is_taxable?: boolean | null;
  discount_paise?: number;
}

export const billingPortalApi = {
  dashboard: (params?: { hospitalId?: string; date?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospitalId) qs.set("hospital_id", params.hospitalId);
    if (params?.date) qs.set("date", params.date);
    const s = qs.toString();
    return get<BillingDashboardData>(`/billing/portal/dashboard${s ? `?${s}` : ""}`);
  },
  dayClose: (params?: { date?: string; hospitalId?: string }) => {
    const qs = new URLSearchParams();
    if (params?.date) qs.set("date", params.date);
    if (params?.hospitalId) qs.set("hospital_id", params.hospitalId);
    const s = qs.toString();
    return get<DayCloseData>(`/billing/portal/day-close${s ? `?${s}` : ""}`);
  },
  listAccounts: (params?: { status?: string; q?: string; page?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.q) qs.set("q", params.q);
    if (params?.page) qs.set("page", String(params.page));
    const s = qs.toString();
    return get<BillingAccountRow[]>(`/billing/portal/accounts${s ? `?${s}` : ""}`);
  },
  account: (id: string) => get<BillingAccountDetail>(`/billing/portal/accounts/${id}`),
  addCharge: (id: string, body: AddChargeInput) =>
    post<BillingAccountSummary>(`/billing/portal/accounts/${id}/charges`, body),
  generateInvoice: (id: string) =>
    post<{ invoice_id: string; invoice_number: string | null; total_paise: number; status: string }>(
      `/billing/portal/accounts/${id}/invoice`,
    ),
  collect: (id: string, body: { amount_paise: number; method: string; reference_no?: string }) =>
    post<CollectReceipt>(`/billing/portal/accounts/${id}/collect`, body),
  discount: (id: string, body: { amount_paise: number; reason: string }) =>
    post<BillingAccountSummary>(`/billing/portal/accounts/${id}/discount`, body),
  refund: (id: string, body: { amount_paise: number; method: string; reason: string }) =>
    post<BillingAccountSummary>(`/billing/portal/accounts/${id}/refund`, body),
  // IPD + packages (E5)
  openIpd: (body: { patient_id: string; hospital_id?: string; payer_id?: string }) =>
    post<BillingAccountDetail>("/billing/portal/accounts/ipd", body),
  advance: (id: string, body: { amount_paise: number; method: string }) =>
    post<BillingAccountSummary>(`/billing/portal/accounts/${id}/advance`, body),
  applyPackage: (id: string, body: { package_id: string }) =>
    post<BillingAccountSummary>(`/billing/portal/accounts/${id}/apply-package`, body),
  discharge: (id: string) =>
    post<BillingAccountDetail>(`/billing/portal/accounts/${id}/discharge`),
  listTariffs: (q?: string) =>
    get<TariffPick[]>(`/billing/portal/tariffs${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  listPackages: () => get<PackagePick[]>("/billing/portal/packages"),
  listPayers: () => get<PayerPick[]>("/billing/portal/payers"),
  searchPatients: (q: string) =>
    get<PatientPick[]>(`/billing/portal/patients?q=${encodeURIComponent(q)}`),
};

export interface PayerPick {
  id: string;
  code: string;
  name: string;
  type: string;
}

// ── Insurance / TPA claims — Epic E6 ────────────────────────────────────────
export interface ClaimEvent {
  id: string;
  status: string;
  note: string | null;
  at: string;
}

export interface InsuranceClaim {
  id: string;
  claim_number: string | null;
  account_id: string;
  payer_id: string;
  patient_id: string;
  payer_name?: string | null;
  patient_name?: string | null;
  policy_no: string | null;
  member_id: string | null;
  preauth_no: string | null;
  payer_claim_no: string | null;
  status: string;
  claimed_paise: number;
  approved_paise: number;
  settled_paise: number;
  disallowed_paise: number;
  copay_paise: number;
  notes: string | null;
  submitted_at: string | null;
  approved_at: string | null;
  settled_at: string | null;
  created_at: string;
  events?: ClaimEvent[];
}

export interface ClaimTransitionInput {
  action: string; // preauth | submit | query | approve | settle | deny
  note?: string;
  preauth_no?: string;
  payer_claim_no?: string;
  approved_paise?: number;
  disallowed_paise?: number;
  copay_paise?: number;
  settled_paise?: number;
}

export const billingClaimsApi = {
  create: (body: {
    account_id: string; payer_id: string; policy_no?: string;
    member_id?: string; claimed_paise: number; copay_paise?: number;
  }) => post<InsuranceClaim>("/billing/claims", body),
  list: (params?: { status?: string; account_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.account_id) qs.set("account_id", params.account_id);
    const s = qs.toString();
    return get<InsuranceClaim[]>(`/billing/claims${s ? `?${s}` : ""}`);
  },
  get: (id: string) => get<InsuranceClaim>(`/billing/claims/${id}`),
  transition: (id: string, body: ClaimTransitionInput) =>
    post<InsuranceClaim>(`/billing/claims/${id}/transition`, body),
};

// ── Blood Bank portal (Phase 1) ─────────────────────────────────────────────
//
// Donor registry, donations, component separation, self-contained TTI/typing
// screening (with the officer HITL release gate), and unit inventory. Query
// keys follow ["blood-bank", entity, optionalId]. Backend: routers/blood_bank.py.

export type BloodGroup = "A+" | "A-" | "B+" | "B-" | "AB+" | "AB-" | "O+" | "O-";
export type DonorStatusValue = "active" | "deferred" | "blacklisted";
export type ScreeningMarker = "pending" | "non_reactive" | "reactive";
export type ScreeningStatusValue = "pending" | "entered" | "passed" | "failed";
export type BloodUnitStatusValue =
  | "quarantine"
  | "available"
  | "reserved"
  | "crossmatched"
  | "issued"
  | "transfused"
  | "discarded"
  | "expired";
export type ComponentTypeValue =
  | "whole_blood"
  | "prbc"
  | "ffp"
  | "platelet"
  | "cryoprecipitate"
  | "prp";

export interface DonorEligibility {
  eligible: boolean;
  reasons: string[];
  next_eligible_date: string | null;
}

export interface BloodDonorListItem {
  id: string;
  donor_code: string;
  full_name: string;
  blood_group: BloodGroup | null;
  gender: string | null;
  mobile: string | null;
  status: DonorStatusValue;
  total_donations: number;
  last_donation_date: string | null;
}

export interface BloodDonorDetail extends BloodDonorListItem {
  patient_id: string | null;
  date_of_birth: string | null;
  email: string | null;
  address_line1: string | null;
  city: string | null;
  district: string | null;
  state: string | null;
  pincode: string | null;
  occupation: string | null;
  weight_kg: number | null;
  deferral_type: "none" | "temporary" | "permanent";
  deferral_reason: string | null;
  deferred_until: string | null;
  registered_hospital_id: string | null;
  consent_data_processing: boolean;
  consent_policy_version: string | null;
  created_at: string | null;
  eligibility: DonorEligibility | null;
}

export interface BloodDonorCreateInput {
  full_name: string;
  blood_group?: BloodGroup;
  date_of_birth?: string;
  gender?: string;
  mobile?: string;
  email?: string;
  city?: string;
  occupation?: string;
  weight_kg?: number;
  last_donation_date?: string;
  registered_hospital_id?: string;
  consent_data_processing: boolean;
}

export interface BloodScreeningDetail {
  id: string;
  donation_id: string;
  abo_group: BloodGroup | null;
  hiv: ScreeningMarker;
  hbsag: ScreeningMarker;
  hcv: ScreeningMarker;
  syphilis: ScreeningMarker;
  malaria: ScreeningMarker;
  status: ScreeningStatusValue;
  tested_at: string | null;
  reviewed_at: string | null;
  remarks: string | null;
}

export interface BloodUnitItem {
  id: string;
  unit_number: string;
  donation_id: string;
  component_type: ComponentTypeValue;
  blood_group: BloodGroup;
  volume_ml: number | null;
  collected_at: string;
  expiry_date: string;
  status: BloodUnitStatusValue;
  storage_location: string | null;
  days_to_expiry: number | null;
  is_expiring_soon: boolean;
}

export interface BloodDonationListItem {
  id: string;
  donation_code: string;
  donor_id: string;
  donor_name: string | null;
  blood_group: BloodGroup | null;
  donation_type: string;
  donation_date: string;
  status: string;
  screening_status: ScreeningStatusValue | null;
  unit_count: number;
}

export interface BloodDonationDetail {
  id: string;
  donation_code: string;
  donor_id: string;
  donor_name: string | null;
  donor_code: string | null;
  hospital_id: string | null;
  donation_type: string;
  donation_date: string;
  bag_number: string | null;
  blood_group: BloodGroup | null;
  volume_ml: number | null;
  hemoglobin: number | null;
  bp_systolic: number | null;
  bp_diastolic: number | null;
  pulse: number | null;
  weight_kg: number | null;
  temperature_c: number | null;
  status: string;
  camp_name: string | null;
  notes: string | null;
  created_at: string | null;
  screening: BloodScreeningDetail | null;
  units: BloodUnitItem[];
}

export interface BloodStockCell {
  component_type: ComponentTypeValue;
  blood_group: BloodGroup;
  available: number;
}

export interface BloodBankMetricsData {
  total_donors: number;
  active_donors: number;
  available_units: number;
  quarantine_units: number;
  reserved_units: number;
  expiring_soon: number;
  expired_units: number;
  pending_screening: number;
  donations_today: number;
  by_group: Record<string, number>;
  stock_grid: BloodStockCell[];
}

export const bloodBankApi = {
  metrics: (hospitalId?: string) =>
    get<BloodBankMetricsData>(`/blood-bank/metrics${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),

  // Donors
  listDonors: (params?: { q?: string; blood_group?: string; status?: string; page?: number; size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.blood_group) qs.set("blood_group", params.blood_group);
    if (params?.status) qs.set("status", params.status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const s = qs.toString();
    return get<BloodDonorListItem[]>(`/blood-bank/donors${s ? `?${s}` : ""}`);
  },
  getDonor: (donorId: string) => get<BloodDonorDetail>(`/blood-bank/donors/${donorId}`),
  registerDonor: (body: BloodDonorCreateInput) =>
    post<BloodDonorDetail>(`/blood-bank/donors`, body),
  updateDonor: (donorId: string, body: Partial<BloodDonorCreateInput>) =>
    patch<BloodDonorDetail>(`/blood-bank/donors/${donorId}`, body),
  deferDonor: (
    donorId: string,
    body: { action: "defer" | "reinstate"; deferral_type?: string; reason?: string; deferred_until?: string },
  ) => post<BloodDonorDetail>(`/blood-bank/donors/${donorId}/defer`, body),

  // Donations + components
  listDonations: (params?: { status?: string; screening_status?: string; page?: number; size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.screening_status) qs.set("screening_status", params.screening_status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const s = qs.toString();
    return get<BloodDonationListItem[]>(`/blood-bank/donations${s ? `?${s}` : ""}`);
  },
  getDonation: (donationId: string) =>
    get<BloodDonationDetail>(`/blood-bank/donations/${donationId}`),
  recordDonation: (body: {
    donor_id: string;
    hospital_id?: string;
    hemoglobin?: number;
    bp_systolic?: number;
    bp_diastolic?: number;
    pulse?: number;
    weight_kg?: number;
    bag_number?: string;
    volume_ml?: number;
    camp_id?: string;
    notes?: string;
  }) => post<BloodDonationDetail>(`/blood-bank/donations`, body),
  separate: (donationId: string, components: { component_type: ComponentTypeValue }[]) =>
    post<BloodDonationDetail>(`/blood-bank/donations/${donationId}/separate`, { components }),

  // Screening (HITL gate)
  enterScreening: (
    donationId: string,
    body: {
      abo_group?: BloodGroup;
      hiv: ScreeningMarker;
      hbsag: ScreeningMarker;
      hcv: ScreeningMarker;
      syphilis: ScreeningMarker;
      malaria: ScreeningMarker;
      remarks?: string;
    },
  ) => post<BloodScreeningDetail>(`/blood-bank/donations/${donationId}/screening`, body),
  reviewScreening: (donationId: string, body: { action: "accept" | "reject"; remarks?: string }) =>
    post<BloodScreeningDetail>(`/blood-bank/donations/${donationId}/screening/review`, body),

  // Inventory
  listUnits: (params?: {
    component_type?: string;
    blood_group?: string;
    status?: string;
    page?: number;
    size?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.component_type) qs.set("component_type", params.component_type);
    if (params?.blood_group) qs.set("blood_group", params.blood_group);
    if (params?.status) qs.set("status", params.status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const s = qs.toString();
    return get<BloodUnitItem[]>(`/blood-bank/units${s ? `?${s}` : ""}`);
  },
  discardUnit: (unitId: string, reason: string) =>
    post<BloodUnitItem>(`/blood-bank/units/${unitId}/discard`, { reason }),

  // ── Phase 2 — clinical transfusion loop ──────────────────────────────────
  listRequests: (params?: { status?: string; page?: number; size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const s = qs.toString();
    return get<BloodRequestListItem[]>(`/blood-bank/requests${s ? `?${s}` : ""}`);
  },
  getRequest: (requestId: string) => get<BloodRequestDetail>(`/blood-bank/requests/${requestId}`),
  createRequest: (body: {
    patient_id: string;
    component_type: ComponentTypeValue;
    blood_group: BloodGroup;
    units_required: number;
    priority?: RequestPriorityValue;
    indication?: string;
    hospital_id?: string;
    account_id?: string;
  }) => post<BloodRequestDetail>(`/blood-bank/requests`, body),
  reserveUnits: (requestId: string) =>
    post<{ reserved: number }>(`/blood-bank/requests/${requestId}/reserve`, {}),
  enterCrossmatch: (
    crossmatchId: string,
    body: { method?: CrossmatchMethodValue; result: CrossmatchResultValue; remarks?: string },
  ) => post<BloodRequestDetail>(`/blood-bank/crossmatch/${crossmatchId}/enter`, body),
  reviewCrossmatch: (crossmatchId: string, body: { action: "accept" | "reject"; remarks?: string }) =>
    post<BloodRequestDetail>(`/blood-bank/crossmatch/${crossmatchId}/review`, body),
  issueUnit: (crossmatchId: string) =>
    post<BloodRequestDetail>(`/blood-bank/crossmatch/${crossmatchId}/issue`, {}),
  transfusionAction: (transfusionId: string, action: "start" | "complete" | "stop") =>
    post<BloodRequestDetail>(`/blood-bank/transfusions/${transfusionId}/action`, { action }),
  reportReaction: (
    transfusionId: string,
    body: { reaction_type: ReactionTypeValue; severity: ReactionSeverityValue; symptoms?: string; action_taken?: string },
  ) => post<BloodRequestDetail>(`/blood-bank/transfusions/${transfusionId}/reaction`, body),

  // ── Phase 3 — analytics, alerts & compliance exports ─────────────────────
  analytics: (days = 30) => get<BloodBankAnalytics>(`/blood-bank/analytics?days=${days}`),
  alerts: () => get<BloodBankAlerts>(`/blood-bank/alerts`),
  exportCsv: (report: "donors" | "stock" | "issues") => getText(`/blood-bank/export/${report}`),

  // ── Phase 3b — donation camps ────────────────────────────────────────────
  listCamps: (params?: { status?: string; page?: number; size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.size) qs.set("size", String(params.size));
    const s = qs.toString();
    return get<BloodCampItem[]>(`/blood-bank/camps${s ? `?${s}` : ""}`);
  },
  getCamp: (campId: string) => get<BloodCampItem>(`/blood-bank/camps/${campId}`),
  createCamp: (body: {
    name: string;
    scheduled_date: string;
    hospital_id?: string;
    location?: string;
    organizer?: string;
    target_units?: number;
    notes?: string;
  }) => post<BloodCampItem>(`/blood-bank/camps`, body),
  updateCampStatus: (campId: string, status: CampStatusValue) =>
    patch<BloodCampItem>(`/blood-bank/camps/${campId}/status`, { status }),

  // Public widget (unauthenticated) + patient-facing reads.
  publicAvailability: () => get<PublicAvailabilityCell[]>(`/blood-bank/public/availability`),
  myDonorCard: () => get<PatientDonorCard>(`/blood-bank/me/card`),
  myBloodRequests: () => get<PatientBloodRequestItem[]>(`/blood-bank/me/requests`),
};

export interface PublicAvailabilityCell {
  blood_group: string;
  available: number;
  status: "out" | "low" | "available";
}

export interface PatientDonorCard {
  is_donor: boolean;
  donor_code: string | null;
  blood_group: string | null;
  total_donations: number | null;
  last_donation_date: string | null;
  status: string | null;
  eligible: boolean | null;
  next_eligible_date: string | null;
}

export interface PatientBloodRequestItem {
  request_code: string;
  component_type: ComponentTypeValue;
  blood_group: BloodGroup;
  units_required: number;
  units_issued: number;
  priority: RequestPriorityValue;
  status: BloodRequestStatusValue;
  created_at: string | null;
}

export type CampStatusValue = "planned" | "active" | "completed" | "cancelled";

export interface BloodCampItem {
  id: string;
  camp_code: string;
  name: string;
  hospital_id: string | null;
  location: string | null;
  organizer: string | null;
  scheduled_date: string;
  target_units: number | null;
  status: CampStatusValue;
  notes: string | null;
  created_at: string | null;
  donations: number;
  donors: number;
  units_collected: number;
}

export interface BloodBankAnalytics {
  window_days: number;
  donations_in_window: number;
  requests_in_window: number;
  units_requested: number;
  units_issued: number;
  wastage_rate: number;
  wasted_units: number;
  total_units: number;
  avg_tat_hours: number;
  retention_rate: number;
  repeat_donors: number;
  total_donors: number;
  component_distribution: Record<string, number>;
  group_distribution: Record<string, number>;
  daily_collections: { date: string; count: number }[];
  requests_by_status: Record<string, number>;
  requests_by_priority: Record<string, number>;
}

export interface BloodBankAlerts {
  low_stock: { blood_group: string; available: number }[];
  expiring: { unit_number: string; component_type: string; blood_group: string; expiry_date: string; days_to_expiry: number }[];
  expiring_count: number;
  recall_donors: { donor_code: string; full_name: string; blood_group: string | null; last_donation_date: string | null }[];
  recall_count: number;
}

export type RequestPriorityValue = "routine" | "urgent" | "emergency";
export type BloodRequestStatusValue =
  | "pending"
  | "reserved"
  | "crossmatched"
  | "issued"
  | "fulfilled"
  | "cancelled";
export type CrossmatchMethodValue = "immediate_spin" | "coombs" | "gel";
export type CrossmatchResultValue = "pending" | "compatible" | "incompatible";
export type CrossmatchStatusValue = "pending" | "reviewed" | "rejected";
export type TransfusionStatusValue = "issued" | "started" | "completed" | "stopped";
export type ReactionTypeValue =
  | "febrile"
  | "allergic"
  | "hemolytic"
  | "anaphylactic"
  | "taco"
  | "trali"
  | "other";
export type ReactionSeverityValue = "mild" | "moderate" | "severe" | "life_threatening";

export interface BloodRequestListItem {
  id: string;
  request_code: string;
  patient_id: string;
  patient_name: string | null;
  component_type: ComponentTypeValue;
  blood_group: BloodGroup;
  units_required: number;
  priority: RequestPriorityValue;
  status: BloodRequestStatusValue;
  indication: string | null;
  required_by: string | null;
  created_at: string | null;
}

export interface BloodCrossmatchItem {
  id: string;
  unit_id: string;
  unit_number: string;
  unit_group: BloodGroup;
  unit_status: BloodUnitStatusValue;
  component_type: ComponentTypeValue;
  method: CrossmatchMethodValue;
  result: CrossmatchResultValue;
  status: CrossmatchStatusValue;
  remarks: string | null;
}

export interface TransfusionReactionItem {
  id: string;
  reaction_type: ReactionTypeValue;
  severity: ReactionSeverityValue;
  symptoms: string | null;
  action_taken: string | null;
  onset_at: string | null;
}

export interface BloodTransfusionItem {
  id: string;
  transfusion_code: string;
  unit_id: string;
  unit_number: string;
  status: TransfusionStatusValue;
  issued_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  charge_paise: number | null;
  reactions: TransfusionReactionItem[];
}

export interface BloodRequestDetail {
  id: string;
  request_code: string;
  patient_id: string;
  patient_name: string | null;
  patient_group: string | null;
  ordered_by: string | null;
  hospital_id: string | null;
  component_type: ComponentTypeValue;
  blood_group: BloodGroup;
  units_required: number;
  priority: RequestPriorityValue;
  status: BloodRequestStatusValue;
  indication: string | null;
  required_by: string | null;
  account_id: string | null;
  notes: string | null;
  created_at: string | null;
  crossmatches: BloodCrossmatchItem[];
  transfusions: BloodTransfusionItem[];
}

// ── Inventory portal (Phase 1) — general non-drug supply chain ───────────────

export type InventoryCategory =
  | "consumable" | "surgical" | "equipment" | "reagent" | "linen"
  | "ppe" | "instrument" | "implant" | "stationery" | "other";

export type InventoryUom =
  | "piece" | "box" | "pack" | "strip" | "bottle" | "vial" | "pair"
  | "roll" | "metre" | "litre" | "kg" | "gram" | "set" | "dozen" | "other";

export type InventoryItemStatus = "active" | "inactive";
export type InventoryStoreType = "central" | "sub_store" | "ward" | "department";
export type InventoryBatchStatus =
  | "active" | "quarantined" | "expired" | "recalled" | "consumed";
/** Derived traffic-light state from on-hand vs reorder point. */
export type InventoryStockStatus = "ok" | "low" | "out";

export interface InventoryItemRow {
  id: string;
  item_code: string;
  barcode: string | null;
  name_en: string;
  name_hi: string | null;
  category: InventoryCategory;
  uom: InventoryUom;
  pack_size: number;
  hsn_code: string | null;
  gst_rate: number;
  reorder_point: number;
  min_stock: number;
  max_stock: number | null;
  par_level: number | null;
  abc_class: string | null;
  is_cold_chain: boolean;
  is_controlled: boolean;
  track_expiry: boolean;
  default_cost_paise: number | null;
  manufacturer: string | null;
  status: InventoryItemStatus;
  total_on_hand: number;
  total_available: number;
  stock_value_paise: number;
  stock_status: InventoryStockStatus;
}

export interface InventoryItemCreateInput {
  item_code: string;
  name_en: string;
  name_hi?: string;
  category: InventoryCategory;
  uom?: InventoryUom;
  pack_size?: number;
  barcode?: string;
  hsn_code?: string;
  gst_rate?: number;
  reorder_point?: number;
  min_stock?: number;
  max_stock?: number;
  par_level?: number;
  is_cold_chain?: boolean;
  is_controlled?: boolean;
  track_expiry?: boolean;
  default_cost_paise?: number;
  manufacturer?: string;
  description_en?: string;
}

export interface InventoryStoreRow {
  id: string;
  hospital_id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  store_type: InventoryStoreType;
  parent_store_id: string | null;
  location_desc: string | null;
  is_active: boolean;
}

export interface InventoryStoreCreateInput {
  hospital_id: string;
  code: string;
  name_en: string;
  name_hi?: string;
  store_type?: InventoryStoreType;
  parent_store_id?: string;
  location_desc?: string;
}

export interface InventoryBatchRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  store_id: string;
  store_name_en: string;
  batch_number: string;
  mfg_date: string | null;
  expiry_date: string | null;
  quantity_available: number;
  quantity_reserved: number;
  cost_price_paise: number | null;
  mrp_paise: number | null;
  status: InventoryBatchStatus;
  vendor_name: string | null;
  received_at: string;
  days_to_expiry: number | null;
}

export interface InventoryDashboardSummary {
  total_items: number;
  active_items: number;
  total_stock_value_paise: number;
  low_stock_count: number;
  out_of_stock_count: number;
  near_expiry_count: number;
  expired_count: number;
  quarantined_count: number;
  store_count: number;
}

export interface InventoryAlertItem {
  item_id: string;
  item_code: string;
  item_name_en: string;
  category: InventoryCategory;
  alert_type: "low_stock" | "out_of_stock" | "near_expiry" | "expired";
  on_hand: number;
  reorder_point: number;
  batch_number: string | null;
  store_name_en: string | null;
  expiry_date: string | null;
  days_to_expiry: number | null;
}

export interface InventoryAlertsResponse {
  low_stock: InventoryAlertItem[];
  out_of_stock: InventoryAlertItem[];
  near_expiry: InventoryAlertItem[];
  expired: InventoryAlertItem[];
}

// Phase 2 — vendors + goods receipt (GRN)
export interface InventoryVendorRow {
  id: string;
  code: string;
  name_en: string;
  name_hi: string | null;
  gstin: string | null;
  drug_license_no: string | null;
  gln: string | null;
  contact_person: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  lead_time_days: number | null;
  is_active: boolean;
}

export interface InventoryVendorCreateInput {
  code: string;
  name_en: string;
  name_hi?: string;
  gstin?: string;
  drug_license_no?: string;
  gln?: string;
  contact_person?: string;
  phone?: string;
  email?: string;
  address?: string;
  lead_time_days?: number;
}

export interface InventoryGrnLineInput {
  item_id: string;
  batch_number: string;
  quantity: number;
  expiry_date?: string;
  mfg_date?: string;
  cost_price_paise?: number;
  mrp_paise?: number;
}

export interface InventoryGrnCreateInput {
  hospital_id: string;
  store_id: string;
  vendor_id?: string;
  invoice_number?: string;
  invoice_date?: string;
  notes?: string;
  lines: InventoryGrnLineInput[];
}

export interface InventoryGrnLineRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  batch_number: string;
  mfg_date: string | null;
  expiry_date: string | null;
  quantity: number;
  cost_price_paise: number | null;
  mrp_paise: number | null;
  supply_batch_id: string | null;
}

export interface InventoryGrnRow {
  id: string;
  grn_number: string;
  hospital_id: string;
  store_id: string;
  store_name_en: string;
  vendor_id: string | null;
  vendor_name_en: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  status: string;
  total_value_paise: number;
  received_at: string;
  line_count: number;
}

export interface InventoryGrnDetail extends InventoryGrnRow {
  notes: string | null;
  lines: InventoryGrnLineRow[];
}

export interface InventoryGs1ParseResult {
  gtin: string | null;
  batch_number: string | null;
  expiry_date: string | null;
  mfg_date: string | null;
  item_id: string | null;
  item_code: string | null;
  item_name_en: string | null;
}

// Phase 3 — indents (requisition → issue / transfer) + cycle counts
export interface InventoryIndentLineRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  quantity_requested: number;
  quantity_approved: number | null;
  quantity_issued: number;
}

export interface InventoryIndentRow {
  id: string;
  indent_number: string;
  hospital_id: string;
  requesting_store_id: string;
  requesting_store_name_en: string;
  source_store_id: string;
  source_store_name_en: string;
  status: string;
  priority: string;
  notes: string | null;
  created_at: string;
  line_count: number;
}

export interface InventoryIndentDetail extends InventoryIndentRow {
  lines: InventoryIndentLineRow[];
}

export interface InventoryIndentCreateInput {
  hospital_id: string;
  requesting_store_id: string;
  source_store_id: string;
  priority?: string;
  notes?: string;
  lines: { item_id: string; quantity_requested: number }[];
}

export interface InventoryStockCountLineRow {
  id: string;
  batch_id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  batch_number: string;
  expiry_date: string | null;
  system_qty: number;
  counted_qty: number | null;
  variance: number | null;
  reason_code: string | null;
  applied: boolean;
}

export interface InventoryStockCountRow {
  id: string;
  count_number: string;
  hospital_id: string;
  store_id: string;
  store_name_en: string;
  status: string;
  notes: string | null;
  created_at: string;
  line_count: number;
}

export interface InventoryStockCountDetail extends InventoryStockCountRow {
  lines: InventoryStockCountLineRow[];
}

// Phase 4 — reorder suggestions, purchase orders, requisitions, returns
export interface InventoryReorderSuggestion {
  item_id: string;
  item_code: string;
  item_name_en: string;
  on_hand: number;
  reorder_point: number;
  max_stock: number | null;
  suggested_qty: number;
  has_open_po: boolean;
}

export interface InventoryPoLineRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  quantity_ordered: number;
  quantity_received: number;
  unit_cost_paise: number | null;
}

export interface InventoryPoRow {
  id: string;
  po_number: string;
  hospital_id: string;
  store_id: string;
  store_name_en: string;
  vendor_id: string;
  vendor_name_en: string;
  status: string;
  expected_date: string | null;
  total_value_paise: number;
  notes: string | null;
  created_at: string;
  line_count: number;
}

export interface InventoryPoDetail extends InventoryPoRow {
  lines: InventoryPoLineRow[];
}

export interface InventoryPoCreateInput {
  hospital_id: string;
  store_id: string;
  vendor_id: string;
  expected_date?: string;
  notes?: string;
  lines: { item_id: string; quantity_ordered: number; unit_cost_paise?: number }[];
}

export interface InventoryRequisitionLineRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  quantity: number;
  suggested_vendor_id: string | null;
}

export interface InventoryRequisitionRow {
  id: string;
  requisition_number: string;
  hospital_id: string;
  store_id: string;
  store_name_en: string;
  status: string;
  po_id: string | null;
  notes: string | null;
  created_at: string;
  line_count: number;
}

export interface InventoryRequisitionDetail extends InventoryRequisitionRow {
  lines: InventoryRequisitionLineRow[];
}

export interface InventoryRequisitionCreateInput {
  hospital_id: string;
  store_id: string;
  notes?: string;
  lines: { item_id: string; quantity: number; suggested_vendor_id?: string }[];
}

export interface InventoryReturnLineRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  batch_id: string | null;
  quantity: number;
  unit_cost_paise: number | null;
}

export interface InventoryReturnRow {
  id: string;
  return_number: string;
  hospital_id: string;
  store_id: string;
  store_name_en: string;
  vendor_id: string | null;
  vendor_name_en: string | null;
  reason: string;
  total_value_paise: number;
  notes: string | null;
  created_at: string;
  line_count: number;
}

export interface InventoryReturnDetail extends InventoryReturnRow {
  lines: InventoryReturnLineRow[];
}

export interface InventoryReturnCreateInput {
  hospital_id: string;
  store_id: string;
  vendor_id?: string;
  reason: string;
  notes?: string;
  lines: { item_id: string; quantity: number; batch_id?: string; unit_cost_paise?: number }[];
}

// Phase 5 — compliance: expiry tiers, recall, cold-chain, controlled register
export interface InventoryExpiryBatch {
  batch_id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  store_id: string;
  store_name_en: string;
  batch_number: string;
  expiry_date: string;
  quantity_available: number;
  days_to_expiry: number;
  is_cold_chain: boolean;
  is_controlled: boolean;
}

export interface InventoryExpiryReport {
  expired: InventoryExpiryBatch[];
  within_7: InventoryExpiryBatch[];
  within_30: InventoryExpiryBatch[];
  within_90: InventoryExpiryBatch[];
  expired_count: number;
  within_7_count: number;
  within_30_count: number;
  within_90_count: number;
}

export interface InventoryRecallRow {
  id: string;
  recall_number: string;
  hospital_id: string | null;
  item_id: string | null;
  batch_number: string;
  recall_class: string;
  status: string;
  reason: string | null;
  affected_batch_count: number;
  affected_quantity: number;
  notes: string | null;
  created_at: string;
}

export interface InventoryRecallCreateInput {
  batch_number: string;
  item_id?: string;
  hospital_id?: string;
  recall_class?: string;
  reason?: string;
  notes?: string;
}

export interface InventoryRecallTraceLocation {
  batch_id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  store_id: string;
  store_name_en: string;
  hospital_id: string;
  quantity_available: number;
  status: string;
}

export interface InventoryRecallTraceReceipt {
  grn_number: string;
  store_name_en: string;
  vendor_name: string | null;
  quantity: number;
  received_at: string;
}

export interface InventoryRecallTrace {
  batch_number: string;
  item_id: string | null;
  locations: InventoryRecallTraceLocation[];
  receipts: InventoryRecallTraceReceipt[];
  total_on_hand: number;
  recalls: InventoryRecallRow[];
}

export interface InventoryExcursionRow {
  id: string;
  hospital_id: string;
  store_id: string;
  store_name_en: string;
  item_id: string | null;
  item_name_en: string | null;
  batch_id: string | null;
  batch_number: string | null;
  temperature_c: number;
  breach_type: string;
  duration_minutes: number | null;
  status: string;
  recorded_at: string;
  notes: string | null;
}

export interface InventoryExcursionCreateInput {
  hospital_id: string;
  store_id: string;
  temperature_c: number;
  breach_type: string;
  item_id?: string;
  batch_id?: string;
  duration_minutes?: number;
  notes?: string;
}

export interface InventoryControlledMovement {
  when: string;
  kind: string;
  document: string;
  store_name_en: string;
  batch_number: string;
  quantity: number;
}

export interface InventoryControlledItem {
  item_id: string;
  item_code: string;
  item_name_en: string;
  on_hand: number;
  batch_count: number;
  movements: InventoryControlledMovement[];
}

// Phase 6 — analytics, digest, AI forecast
export interface InventoryCategoryValue { category: string; value_paise: number; item_count: number; }
export interface InventoryAbcBucket { abc_class: string; item_count: number; value_paise: number; }
export interface InventoryMover { item_id: string; item_code: string; item_name_en: string; out_qty: number; }

export interface InventoryAnalytics {
  total_items: number;
  active_items: number;
  total_stock_value_paise: number;
  stock_out_count: number;
  low_stock_count: number;
  near_expiry_count: number;
  expired_count: number;
  open_recalls: number;
  open_excursions: number;
  value_by_category: InventoryCategoryValue[];
  abc: InventoryAbcBucket[];
  fast_movers: InventoryMover[];
  slow_movers: InventoryMover[];
}

export interface InventoryDigestRow { label: string; detail: string; }
export interface InventoryDigest {
  generated_at: string;
  low_stock_count: number;
  expiring_30_count: number;
  open_recalls: number;
  open_excursions: number;
  low_stock: InventoryDigestRow[];
  expiring_30: InventoryDigestRow[];
}

export interface InventoryForecastRow {
  id: string;
  item_id: string;
  item_code: string;
  item_name_en: string;
  window_days: number;
  total_out: number;
  avg_daily_use: number;
  on_hand: number;
  lead_time_days: number;
  suggested_order_qty: number;
  rationale: string | null;
  status: string;
  requisition_id: string | null;
  created_at: string;
}

export interface InventoryForecastGenerate {
  generated: number;
  briefing: string;
  forecasts: InventoryForecastRow[];
}

/** Inventory portal client. Mirrors `/api/inventory/*` (see
 *  `backend/app/routers/inventory_portal.py`). */
export const inventoryPortalApi = {
  summary: (hospitalId?: string) =>
    get<InventoryDashboardSummary>(
      `/inventory/summary${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
    ),
  alerts: (hospitalId?: string) =>
    get<InventoryAlertsResponse>(
      `/inventory/alerts${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
    ),
  listItems: (params?: {
    hospital_id?: string;
    search?: string;
    category?: string;
    status?: string;
    stock_status?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.search) qs.set("search", params.search);
    if (params?.category) qs.set("category", params.category);
    if (params?.status) qs.set("status", params.status);
    if (params?.stock_status) qs.set("stock_status", params.stock_status);
    const s = qs.toString();
    return get<InventoryItemRow[]>(`/inventory/items${s ? `?${s}` : ""}`);
  },
  getItem: (itemId: string, hospitalId?: string) =>
    get<InventoryItemRow>(
      `/inventory/items/${itemId}${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
    ),
  createItem: (body: InventoryItemCreateInput) =>
    post<InventoryItemRow>(`/inventory/items`, body),
  updateItem: (itemId: string, body: Partial<InventoryItemCreateInput> & { status?: InventoryItemStatus; abc_class?: string }) =>
    patch<InventoryItemRow>(`/inventory/items/${itemId}`, body),
  listStores: (hospitalId?: string) =>
    get<InventoryStoreRow[]>(
      `/inventory/stores${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
    ),
  createStore: (body: InventoryStoreCreateInput) =>
    post<InventoryStoreRow>(`/inventory/stores`, body),
  listBatches: (params?: {
    hospital_id?: string;
    item_id?: string;
    store_id?: string;
    status?: string;
    near_expiry?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.item_id) qs.set("item_id", params.item_id);
    if (params?.store_id) qs.set("store_id", params.store_id);
    if (params?.status) qs.set("status", params.status);
    if (params?.near_expiry) qs.set("near_expiry", "true");
    const s = qs.toString();
    return get<InventoryBatchRow[]>(`/inventory/batches${s ? `?${s}` : ""}`);
  },

  // Phase 2 — vendors
  listVendors: (params?: { search?: string; active_only?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.active_only) qs.set("active_only", "true");
    const s = qs.toString();
    return get<InventoryVendorRow[]>(`/inventory/vendors${s ? `?${s}` : ""}`);
  },
  getVendor: (vendorId: string) => get<InventoryVendorRow>(`/inventory/vendors/${vendorId}`),
  createVendor: (body: InventoryVendorCreateInput) =>
    post<InventoryVendorRow>(`/inventory/vendors`, body),
  updateVendor: (vendorId: string, body: Partial<InventoryVendorCreateInput> & { is_active?: boolean }) =>
    patch<InventoryVendorRow>(`/inventory/vendors/${vendorId}`, body),

  // Phase 2 — goods receipt (GRN)
  listGoodsReceipts: (params?: { hospital_id?: string; store_id?: string; vendor_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.store_id) qs.set("store_id", params.store_id);
    if (params?.vendor_id) qs.set("vendor_id", params.vendor_id);
    const s = qs.toString();
    return get<InventoryGrnRow[]>(`/inventory/goods-receipts${s ? `?${s}` : ""}`);
  },
  getGoodsReceipt: (grnId: string) => get<InventoryGrnDetail>(`/inventory/goods-receipts/${grnId}`),
  createGoodsReceipt: (body: InventoryGrnCreateInput) =>
    post<InventoryGrnDetail>(`/inventory/goods-receipts`, body),
  parseGs1: (barcode: string) =>
    post<InventoryGs1ParseResult>(`/inventory/parse-gs1`, { barcode }),

  // Phase 3 — indents
  listIndents: (params?: { hospital_id?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.status) qs.set("status", params.status);
    const s = qs.toString();
    return get<InventoryIndentRow[]>(`/inventory/indents${s ? `?${s}` : ""}`);
  },
  getIndent: (id: string) => get<InventoryIndentDetail>(`/inventory/indents/${id}`),
  createIndent: (body: InventoryIndentCreateInput) =>
    post<InventoryIndentDetail>(`/inventory/indents`, body),
  approveIndent: (id: string, lines: { line_id: string; quantity_approved: number }[] = []) =>
    post<InventoryIndentDetail>(`/inventory/indents/${id}/approve`, { lines }),
  issueIndent: (id: string) => post<InventoryIndentDetail>(`/inventory/indents/${id}/issue`, {}),
  cancelIndent: (id: string) => post<InventoryIndentDetail>(`/inventory/indents/${id}/cancel`, {}),
  rejectIndent: (id: string) => post<InventoryIndentDetail>(`/inventory/indents/${id}/reject`, {}),

  // Phase 3 — cycle counts
  listStockCounts: (params?: { hospital_id?: string; store_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.store_id) qs.set("store_id", params.store_id);
    const s = qs.toString();
    return get<InventoryStockCountRow[]>(`/inventory/stock-counts${s ? `?${s}` : ""}`);
  },
  getStockCount: (id: string) => get<InventoryStockCountDetail>(`/inventory/stock-counts/${id}`),
  createStockCount: (body: { hospital_id: string; store_id: string; notes?: string }) =>
    post<InventoryStockCountDetail>(`/inventory/stock-counts`, body),
  updateCountLine: (id: string, lineId: string, body: { counted_qty: number; reason_code?: string }) =>
    patch<InventoryStockCountDetail>(`/inventory/stock-counts/${id}/lines/${lineId}`, body),
  completeStockCount: (id: string) =>
    post<InventoryStockCountDetail>(`/inventory/stock-counts/${id}/complete`, {}),

  // Phase 4 — reorder suggestions
  reorderSuggestions: (hospitalId?: string) =>
    get<InventoryReorderSuggestion[]>(`/inventory/reorder-suggestions${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),

  // Phase 4 — purchase orders
  listPurchaseOrders: (params?: { hospital_id?: string; status?: string; vendor_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.status) qs.set("status", params.status);
    if (params?.vendor_id) qs.set("vendor_id", params.vendor_id);
    const s = qs.toString();
    return get<InventoryPoRow[]>(`/inventory/purchase-orders${s ? `?${s}` : ""}`);
  },
  getPurchaseOrder: (id: string) => get<InventoryPoDetail>(`/inventory/purchase-orders/${id}`),
  createPurchaseOrder: (body: InventoryPoCreateInput) => post<InventoryPoDetail>(`/inventory/purchase-orders`, body),
  approvePurchaseOrder: (id: string) => post<InventoryPoDetail>(`/inventory/purchase-orders/${id}/approve`, {}),
  sendPurchaseOrder: (id: string) => post<InventoryPoDetail>(`/inventory/purchase-orders/${id}/send`, {}),
  cancelPurchaseOrder: (id: string) => post<InventoryPoDetail>(`/inventory/purchase-orders/${id}/cancel`, {}),

  // Phase 4 — requisitions
  listRequisitions: (params?: { hospital_id?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.status) qs.set("status", params.status);
    const s = qs.toString();
    return get<InventoryRequisitionRow[]>(`/inventory/requisitions${s ? `?${s}` : ""}`);
  },
  getRequisition: (id: string) => get<InventoryRequisitionDetail>(`/inventory/requisitions/${id}`),
  createRequisition: (body: InventoryRequisitionCreateInput) => post<InventoryRequisitionDetail>(`/inventory/requisitions`, body),
  approveRequisition: (id: string) => post<InventoryRequisitionDetail>(`/inventory/requisitions/${id}/approve`, {}),
  rejectRequisition: (id: string) => post<InventoryRequisitionDetail>(`/inventory/requisitions/${id}/reject`, {}),
  convertRequisition: (id: string, body: { vendor_id: string; expected_date?: string }) =>
    post<InventoryPoDetail>(`/inventory/requisitions/${id}/convert`, body),

  // Phase 4 — vendor returns
  listReturns: (params?: { hospital_id?: string; vendor_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.vendor_id) qs.set("vendor_id", params.vendor_id);
    const s = qs.toString();
    return get<InventoryReturnRow[]>(`/inventory/returns${s ? `?${s}` : ""}`);
  },
  getReturn: (id: string) => get<InventoryReturnDetail>(`/inventory/returns/${id}`),
  createReturn: (body: InventoryReturnCreateInput) => post<InventoryReturnDetail>(`/inventory/returns`, body),

  // Phase 5 — compliance
  expiryReport: (hospitalId?: string) =>
    get<InventoryExpiryReport>(`/inventory/expiry-report${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  listRecalls: (hospitalId?: string) =>
    get<InventoryRecallRow[]>(`/inventory/recalls${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  createRecall: (body: InventoryRecallCreateInput) => post<InventoryRecallRow>(`/inventory/recalls`, body),
  closeRecall: (id: string) => post<InventoryRecallRow>(`/inventory/recalls/${id}/close`, {}),
  recallTrace: (params: { batch_number: string; item_id?: string; hospital_id?: string }) => {
    const qs = new URLSearchParams({ batch_number: params.batch_number });
    if (params.item_id) qs.set("item_id", params.item_id);
    if (params.hospital_id) qs.set("hospital_id", params.hospital_id);
    return get<InventoryRecallTrace>(`/inventory/recall-trace?${qs.toString()}`);
  },
  listColdChain: (params?: { hospital_id?: string; store_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.store_id) qs.set("store_id", params.store_id);
    const s = qs.toString();
    return get<InventoryExcursionRow[]>(`/inventory/cold-chain${s ? `?${s}` : ""}`);
  },
  recordExcursion: (body: InventoryExcursionCreateInput) => post<InventoryExcursionRow>(`/inventory/cold-chain`, body),
  resolveExcursion: (id: string, body: { action: string; notes?: string }) =>
    post<InventoryExcursionRow>(`/inventory/cold-chain/${id}/resolve`, body),
  controlledRegister: (hospitalId?: string) =>
    get<InventoryControlledItem[]>(`/inventory/controlled-register${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),

  // Phase 6 — analytics, digest, CSV exports, AI forecast (HITL)
  analytics: (hospitalId?: string) =>
    get<InventoryAnalytics>(`/inventory/analytics${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  digest: (hospitalId?: string) =>
    get<InventoryDigest>(`/inventory/digest${hospitalId ? `?hospital_id=${hospitalId}` : ""}`),
  /** Direct CSV URLs (reads are open) — use with an <a download> link. */
  valuationCsvUrl: (hospitalId?: string) =>
    `${BASE}/inventory/reports/valuation.csv${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
  expiryCsvUrl: (hospitalId?: string) =>
    `${BASE}/inventory/reports/expiry.csv${hospitalId ? `?hospital_id=${hospitalId}` : ""}`,
  listForecasts: (params?: { hospital_id?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.hospital_id) qs.set("hospital_id", params.hospital_id);
    if (params?.status) qs.set("status", params.status);
    const s = qs.toString();
    return get<InventoryForecastRow[]>(`/inventory/forecasts${s ? `?${s}` : ""}`);
  },
  generateForecasts: (hospitalId: string) =>
    post<InventoryForecastGenerate>(`/inventory/forecasts/generate?hospital_id=${hospitalId}`, {}),
  acceptForecast: (id: string) => post<InventoryForecastRow>(`/inventory/forecasts/${id}/accept`, {}),
  dismissForecast: (id: string) => post<InventoryForecastRow>(`/inventory/forecasts/${id}/dismiss`, {}),
};

export { ApiError };
