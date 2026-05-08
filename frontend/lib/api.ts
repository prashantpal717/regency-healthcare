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

async function request<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const token = useAppStore.getState().token;
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(init.headers ?? {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };

  const res = await fetch(`${BASE}${path}`, { ...init, headers });

  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new ApiError(res.status, text);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const get = <T>(path: string) => request<T>(path);
const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });
const patch = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "PATCH", body: JSON.stringify(body) });

// ── Auth ──────────────────────────────────────────────────────────────────────
export const authApi = {
  sendOtp: (mobile: string) => post<{ message: string }>("/auth/otp/send", { mobile }),
  verifyOtp: (mobile: string, otp: string) =>
    post<{ access_token: string; token_type: string }>(
      "/auth/otp/verify",
      { mobile, otp }
    ),
};

// ── Hospitals ─────────────────────────────────────────────────────────────────
export const hospitalsApi = {
  list: () => get<HospitalSummary[]>("/hospitals"),
  get: (id: string) => get<HospitalDetail>(`/hospitals/${id}`),
};

// ── Specialties ───────────────────────────────────────────────────────────────
export const specialtiesApi = {
  list: () => get<Specialty[]>("/specialties"),
};

// ── Doctors ───────────────────────────────────────────────────────────────────
export const doctorsApi = {
  list: (params?: { specialty?: string; city?: string; search?: string }) => {
    const qs = new URLSearchParams(
      Object.entries(params ?? {}).filter(([, v]) => v) as [string, string][]
    ).toString();
    return get<DoctorCard[]>(`/doctors${qs ? `?${qs}` : ""}`);
  },
  get: (id: string) => get<DoctorDetail>(`/doctors/${id}`),
  slots: (id: string, date: string) =>
    get<SlotGroup[]>(`/doctors/${id}/slots?date=${date}`),
};

// ── Appointments ──────────────────────────────────────────────────────────────
export const appointmentsApi = {
  book: (body: BookAppointmentRequest) =>
    post<AppointmentSummary>("/appointments", body),
  list: () => get<AppointmentSummary[]>("/appointments/mine"),
  cancel: (id: string, reason?: string) =>
    patch<AppointmentSummary>(`/appointments/${id}/cancel`, { reason }),
};

// ── Patient portal ────────────────────────────────────────────────────────────
export const portalApi = {
  dashboard: () => get<PatientDashboard>("/patients/me/dashboard"),
  vitals: () => get<VitalRecord[]>("/patients/me/vitals"),
  records: () => get<HealthRecord[]>("/patients/me/records"),
  medications: () => get<Medication[]>("/patients/me/medications"),
};

// ── Operations ────────────────────────────────────────────────────────────────
export const operationsApi = {
  metrics: (facilityId?: string) =>
    get<OperationsData>(
      `/operations/metrics${facilityId ? `?facility_id=${facilityId}` : ""}`
    ),
};

// ── Co-Pilot ─── streaming responses, caller handles SSE directly ─────────────
export const copilotApi = {
  briefUrl: "/api/copilot/brief",
  soapUrl: "/api/copilot/soap",
};

// ── Grievance ─────────────────────────────────────────────────────────────────
export const grievanceApi = {
  submit: (body: GrievanceRequest) =>
    post<{ id: string; message: string }>("/grievance", body),
  list: () => get<GrievanceItem[]>("/grievance"),
  updateStatus: (id: string, status: GrievanceStatus) =>
    patch<GrievanceItem>(`/grievance/${id}/status`, { status }),
};

// ── Aria (SSE) ────────────────────────────────────────────────────────────────
export const ariaApi = {
  chatUrl: "/api/aria/chat",
};

// ── Search ────────────────────────────────────────────────────────────────────
export const searchApi = {
  query: (q: string) => get<SearchResult[]>(`/search?q=${encodeURIComponent(q)}`),
};

// ── Domain types ──────────────────────────────────────────────────────────────
export interface HospitalSummary {
  id: string;
  name: string;
  city: string;
  address: string;
  phone: string;
  nabh_accredited: boolean;
  image_url: string | null;
}

export interface HospitalDetail extends HospitalSummary {
  specialties: string[];
  bed_count: number;
  icu_count: number;
  emergency_phone: string;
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
  doctor_name: string;
  specialty: string;
  hospital: string;
  appointment_date: string;
  start_time: string;
  status: "confirmed" | "completed" | "cancelled" | "no_show";
  type: "opd" | "teleconsult" | "emergency";
  chief_complaint: string | null;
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
  dob: string | null;
  gender: string | null;
  blood_group: string | null;
  health_score: number | null;
  ai_summary: string | null;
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

export interface RiskScore {
  condition: string;
  score: number;
  level: "low" | "moderate" | "high";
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
}

export interface OperationsAlert {
  id: string;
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

export { ApiError };
