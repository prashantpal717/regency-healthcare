/**
 * MSW handler barrel — aggregates every domain handler into a single
 * array consumed by `browser.ts` and `server.ts`.
 *
 * This file defines handlers for the public-facing API domains (auth,
 * hospitals, specialties, doctors, appointments, patient portal,
 * operations, pharmacy, grievance, Aria, search, staff auth).
 *
 * Doctor-portal handlers live in `handlers/doctor.ts` and are merged in
 * via the `doctorHandlers` import at the bottom of the exported array.
 *
 * Seed data (HOSPITALS, SPECIALTIES, DOCTORS, etc.) is co-located here
 * so mock responses always reflect the same shape as the real API.
 */

import { http, HttpResponse } from "msw";

import { doctorHandlers } from "./handlers/doctor";
import { ariaHandlers }   from "./handlers/aria";
import { inventoryHandlers } from "./handlers/inventory";
import { feedbackHandlers } from "./handlers/feedback";

// ── Seed-matching mock data ───────────────────────────────────────────────────
const HOSPITALS = [
  { id: "h1", name: "Regency Hospital Kanpur", city: "Kanpur", address: "Civil Lines, Kanpur — 208001", phone: "0512-1234567", nabh_accredited: true, image_url: "https://images.unsplash.com/photo-1586773860418-d37222d8fce3?w=800&auto=format&fit=crop&q=70" },
  { id: "h2", name: "Regency Hospital Lucknow", city: "Lucknow", address: "Hazratganj, Lucknow — 226001", phone: "0522-7654321", nabh_accredited: true, image_url: "https://images.unsplash.com/photo-1538108149393-fbbd81895907?w=800&auto=format&fit=crop&q=70" },
  { id: "h3", name: "Regency Hospital Gorakhpur", city: "Gorakhpur", address: "Medical College Road, Gorakhpur — 273013", phone: "0551-9876543", nabh_accredited: false, image_url: "https://images.unsplash.com/photo-1576091160550-2173dba999ef?w=800&auto=format&fit=crop&q=70" },
];

const SPECIALTIES = [
  { id: "s1", name: "Cardiology", name_hi: "हृदयरोग", icon: "❤️", doctor_count: 5 },
  { id: "s2", name: "Orthopedics", name_hi: "अस्थिरोग", icon: "🦴", doctor_count: 4 },
  { id: "s3", name: "Neurology", name_hi: "तंत्रिकारोग", icon: "🧠", doctor_count: 3 },
  { id: "s4", name: "Pediatrics", name_hi: "बालरोग", icon: "👶", doctor_count: 6 },
  { id: "s5", name: "General Medicine", name_hi: "सामान्य चिकित्सा", icon: "🩺", doctor_count: 8 },
  { id: "s6", name: "Gynecology", name_hi: "स्त्रीरोग", icon: "🌸", doctor_count: 4 },
  { id: "s7", name: "Dermatology", name_hi: "त्वचारोग", icon: "🪷", doctor_count: 3 },
  { id: "s8", name: "Ophthalmology", name_hi: "नेत्ररोग", icon: "👁️", doctor_count: 2 },
];

const DOCTORS = [
  {
    id: "d1", name: "Dr. Priya Sharma", specialty: "Cardiology", specialty_hi: "हृदयरोग",
    hospital: "Regency Hospital Kanpur", city: "Kanpur", experience_years: 15,
    rating: 4.9, review_count: 248, consultation_fee: 800,
    languages: ["Hindi", "English"], available_days: ["Mon", "Wed", "Fri"],
    image_url: "https://api.dicebear.com/7.x/avataaars/svg?seed=Priya&backgroundColor=b6e3f4",
    qualifications: ["MBBS", "MD", "DM (Cardiology)"],
    bio: "Dr. Priya Sharma is a senior cardiologist with over 15 years of experience in interventional cardiology.",
    next_available: new Date(Date.now() + 86400000).toISOString(),
  },
  {
    id: "d2", name: "Dr. Amit Verma", specialty: "Orthopedics", specialty_hi: "अस्थिरोग",
    hospital: "Regency Hospital Lucknow", city: "Lucknow", experience_years: 12,
    rating: 4.7, review_count: 182, consultation_fee: 700,
    languages: ["Hindi", "English"], available_days: ["Tue", "Thu", "Sat"],
    image_url: "https://api.dicebear.com/7.x/avataaars/svg?seed=Amit&backgroundColor=c0aede",
    qualifications: ["MBBS", "MS (Ortho)"],
    bio: "Specialist in joint replacement and sports injuries.",
    next_available: null,
  },
  {
    id: "d3", name: "Dr. Sunita Gupta", specialty: "Pediatrics", specialty_hi: "बालरोग",
    hospital: "Regency Hospital Gorakhpur", city: "Gorakhpur", experience_years: 10,
    rating: 4.8, review_count: 316, consultation_fee: 600,
    languages: ["Hindi"], available_days: ["Mon", "Tue", "Wed", "Thu", "Fri"],
    image_url: "https://api.dicebear.com/7.x/avataaars/svg?seed=Sunita&backgroundColor=ffd5dc",
    qualifications: ["MBBS", "DCH", "MD (Pediatrics)"],
    bio: "Dedicated pediatrician focused on child health and development.",
    next_available: new Date(Date.now() + 172800000).toISOString(),
  },
];

const SLOTS = Array.from({ length: 8 }, (_, i) => ({
  id: `slot-${i + 1}`,
  start_time: `${9 + i}:00`,
  end_time: `${9 + i}:30`,
  is_available: i !== 2 && i !== 5,
}));

const DASHBOARD = {
  patient: {
    id: "p1", name: "Ramesh Verma", mobile: "7986125870",
    dob: "1968-05-14", gender: "male", blood_group: "B+",
    health_score: 62,
    ai_summary: "Your health indicators are generally good. Blood pressure is within normal range. Consider increasing physical activity to improve your cardiovascular health score.",
  },
  latest_vitals: {
    id: "v1", recorded_at: new Date(Date.now() - 3600000).toISOString(),
    bp_systolic: 122, bp_diastolic: 80, heart_rate: 72,
    spo2: 98, weight_kg: 74, blood_sugar: 96,
  },
  upcoming_appointments: [
    {
      id: "a1", doctor_name: "Dr. Priya Sharma", specialty: "Cardiology",
      hospital: "Regency Hospital Kanpur",
      appointment_date: new Date(Date.now() + 5 * 86400000).toISOString().split("T")[0],
      start_time: "10:00", status: "confirmed", type: "opd", chief_complaint: "Chest discomfort",
    },
  ],
  active_medications: [
    { id: "m1", name: "Metformin", dosage: "500mg", frequency: "Twice daily", refill_due: new Date(Date.now() + 5 * 86400000).toISOString(), with_food: true },
    { id: "m2", name: "Atorvastatin", dosage: "10mg", frequency: "Once daily", refill_due: null, with_food: false },
  ],
  risk_scores: [
    { condition: "Diabetes", score: 45, level: "moderate" },
    { condition: "Cardiovascular", score: 22, level: "low" },
    { condition: "Hypertension", score: 30, level: "low" },
  ],
};

// Per-facility operational data — picked by ?facility_id query string.
const OPERATIONS_BY_FACILITY: Record<string, any> = {
  h1: {
    facility_id: "h1",
    metrics: [
      {
        key: "bed_occupancy",
        value_current: 186, value_total: 240, unit: "%",
        trend: "up", alert_level: "warn",
        delta_label: "↑ 3% from yesterday",
        sub_label: "186 / 240 beds",
      },
      {
        key: "opd_queue",
        value_current: 142, value_total: null, unit: "patients",
        trend: "up", alert_level: "ok",
        sub_label: "Avg wait: 18 min",
        status_label: "AI: No bottleneck",
      },
      {
        key: "icu_availability",
        value_current: 3, value_total: 24, unit: "beds",
        trend: "down", alert_level: "critical",
        sub_label: "of 24 ICU beds free",
        status_label: "⚠ High occupancy alert",
      },
      {
        key: "surgeries_today",
        value_current: 11, value_total: null, unit: "cases",
        trend: "stable", alert_level: "ok",
        sub_label: "8 done · 3 pending",
        status_label: "On schedule",
        breakdown: { done: 8, pending: 3 },
      },
    ],
    alerts: [
      { id: "al1", title: "ICU Capacity Warning", message: "Predicted 2 new admissions in next 4 hours. Recommend activating step-down bed protocol immediately.", severity: "critical", created_at: new Date(Date.now() - 600000).toISOString() },
      { id: "al2", title: "OPD Surge Predicted 2–4 PM", message: "AI forecasts 35% above-average OPD volume. Recommend deploying 1 additional resident physician.", severity: "warn", created_at: new Date(Date.now() - 1800000).toISOString() },
      { id: "al3", title: "Blood Bank — Optimal Stock", message: "All blood types adequately stocked. O-negative has 14-day buffer. No procurement action needed.", severity: "ok", created_at: new Date(Date.now() - 3600000).toISOString() },
    ],
    department_loads: [
      { department_name: "Cardiology", load_percent: 89, current_patients: 17, average_wait_minutes: 28 },
      { department_name: "Orthopedics", load_percent: 62, current_patients: 12, average_wait_minutes: 15 },
      { department_name: "Neurology", load_percent: 74, current_patients: 11, average_wait_minutes: 22 },
      { department_name: "Emergency & ICU", load_percent: 87, current_patients: 23, average_wait_minutes: 8 },
      { department_name: "Gastroenterology", load_percent: 70, current_patients: 14, average_wait_minutes: 18 },
      { department_name: "Gynecology & Obs", load_percent: 55, current_patients: 9, average_wait_minutes: 12 },
    ],
  },
  h2: {
    facility_id: "h2",
    metrics: [
      {
        key: "bed_occupancy",
        value_current: 143, value_total: 220, unit: "%",
        trend: "down", alert_level: "ok",
        delta_label: "↓ 2% from yesterday",
        sub_label: "143 / 220 beds",
      },
      {
        key: "opd_queue",
        value_current: 98, value_total: null, unit: "patients",
        trend: "stable", alert_level: "ok",
        sub_label: "Avg wait: 12 min",
        status_label: "AI: Flow normal",
      },
      {
        key: "icu_availability",
        value_current: 7, value_total: 18, unit: "beds",
        trend: "up", alert_level: "warn",
        sub_label: "of 18 ICU beds free",
        status_label: "Moderate availability",
      },
      {
        key: "surgeries_today",
        value_current: 14, value_total: null, unit: "cases",
        trend: "up", alert_level: "ok",
        sub_label: "10 done · 4 pending",
        status_label: "Ahead of schedule",
        breakdown: { done: 10, pending: 4 },
      },
    ],
    alerts: [
      { id: "al4", title: "Pharmacy Restock Due", message: "Cardiac medications below 7-day buffer. Recommend placing reorder by EOD today.", severity: "warn", created_at: new Date(Date.now() - 1200000).toISOString() },
      { id: "al5", title: "OPD Throughput — Strong", message: "Wait times 22% below target. Patient satisfaction trending up week-over-week.", severity: "ok", created_at: new Date(Date.now() - 2400000).toISOString() },
      { id: "al6", title: "Maintenance Window Tonight", message: "Cath-lab 2 scheduled offline 11 PM–2 AM for calibration. Reroute non-urgent cases to Cath-lab 1.", severity: "ok", created_at: new Date(Date.now() - 4500000).toISOString() },
    ],
    department_loads: [
      { department_name: "Cardiology", load_percent: 72, current_patients: 14, average_wait_minutes: 18 },
      { department_name: "Orthopedics", load_percent: 80, current_patients: 16, average_wait_minutes: 24 },
      { department_name: "Neurology", load_percent: 55, current_patients: 8, average_wait_minutes: 14 },
      { department_name: "Emergency & ICU", load_percent: 68, current_patients: 18, average_wait_minutes: 10 },
      { department_name: "Gastroenterology", load_percent: 45, current_patients: 7, average_wait_minutes: 11 },
      { department_name: "Gynecology & Obs", load_percent: 78, current_patients: 13, average_wait_minutes: 16 },
    ],
  },
  h3: {
    facility_id: "h3",
    metrics: [
      {
        key: "bed_occupancy",
        value_current: 94, value_total: 180, unit: "%",
        trend: "stable", alert_level: "ok",
        delta_label: "→ no change from yesterday",
        sub_label: "94 / 180 beds",
      },
      {
        key: "opd_queue",
        value_current: 76, value_total: null, unit: "patients",
        trend: "down", alert_level: "ok",
        sub_label: "Avg wait: 9 min",
        status_label: "AI: Light load",
      },
      {
        key: "icu_availability",
        value_current: 9, value_total: 16, unit: "beds",
        trend: "stable", alert_level: "ok",
        sub_label: "of 16 ICU beds free",
        status_label: "Healthy availability",
      },
      {
        key: "surgeries_today",
        value_current: 6, value_total: null, unit: "cases",
        trend: "stable", alert_level: "ok",
        sub_label: "5 done · 1 pending",
        status_label: "On schedule",
        breakdown: { done: 5, pending: 1 },
      },
    ],
    alerts: [
      { id: "al7", title: "Telemedicine Slot Underutilised", message: "60% of teleconsult slots unfilled this week. Recommend opening to neighbouring districts.", severity: "warn", created_at: new Date(Date.now() - 900000).toISOString() },
      { id: "al8", title: "All Departments Within Targets", message: "No department exceeding 70% load. Operations running at healthy steady-state.", severity: "ok", created_at: new Date(Date.now() - 3000000).toISOString() },
      { id: "al9", title: "Vaccination Drive Reminder", message: "District health office requesting capacity for 200 doses tomorrow. OPD has bandwidth.", severity: "ok", created_at: new Date(Date.now() - 5400000).toISOString() },
    ],
    department_loads: [
      { department_name: "Cardiology", load_percent: 45, current_patients: 6, average_wait_minutes: 11 },
      { department_name: "Orthopedics", load_percent: 50, current_patients: 7, average_wait_minutes: 13 },
      { department_name: "Neurology", load_percent: 38, current_patients: 4, average_wait_minutes: 9 },
      { department_name: "Emergency & ICU", load_percent: 60, current_patients: 11, average_wait_minutes: 7 },
      { department_name: "Gastroenterology", load_percent: 55, current_patients: 8, average_wait_minutes: 12 },
      { department_name: "Gynecology & Obs", load_percent: 42, current_patients: 5, average_wait_minutes: 10 },
    ],
  },
};

// ── HR / Employee mock data (HR programme S1) ───────────────────────────────────
const _today = new Date();
const _plusDays = (n: number) => new Date(_today.getTime() + n * 86400000).toISOString().slice(0, 10);

interface MockEmployee {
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

const HR_DEPARTMENTS = [
  { id: "dep1", hospital_id: "h1", name_en: "Nursing", name_hi: "नर्सिंग", code: "NUR", is_active: true },
  { id: "dep2", hospital_id: "h1", name_en: "ICU", name_hi: "आईसीयू", code: "ICU", is_active: true },
];
const HR_DESIGNATIONS = [
  { id: "des1", name_en: "Consultant", name_hi: "परामर्शदाता", grade: "C1", is_active: true },
  { id: "des2", name_en: "Staff Nurse", name_hi: "स्टाफ नर्स", grade: "N2", is_active: true },
];
const HR_EMPLOYEES: MockEmployee[] = [
  {
    id: "emp1", employee_code: "REG-0001", full_name: "Dr. Rajesh Sharma",
    employment_type: "consultant", status: "active", is_active: true,
    hospital_id: "h1", hospital_name_en: "Regency Kanpur",
    department_id: null, department_name_en: null,
    designation_id: "des1", designation_name_en: "Consultant", date_of_joining: "2022-04-01",
  },
  {
    id: "emp2", employee_code: "REG-0002", full_name: "Anita Verma",
    employment_type: "full_time", status: "active", is_active: true,
    hospital_id: "h1", hospital_name_en: "Regency Kanpur",
    department_id: "dep1", department_name_en: "Nursing",
    designation_id: "des2", designation_name_en: "Staff Nurse", date_of_joining: "2024-12-01",
  },
];
const HR_LICENSES: Record<string, unknown[]> = {
  emp1: [{ id: "lic1", license_type: "nmc", license_number: "NMC10001", issuing_authority: "National Medical Commission", issued_on: "2019-01-01", expires_on: _plusDays(18), status: "expiring_soon", days_to_expiry: 18 }],
  emp2: [{ id: "lic2", license_type: "nursing_council", license_number: "UPN-44521", issuing_authority: "UP Nurses & Midwives Council", issued_on: "2021-06-01", expires_on: _plusDays(25), status: "expiring_soon", days_to_expiry: 25 }],
};

// Mutable in-memory leave requests for the S2 ESS + HR approval mocks.
interface MockLeaveRequest {
  id: string; employee_id: string; employee_name: string | null;
  leave_type_id: string; leave_code: string; leave_name_en: string;
  start_date: string; end_date: string; days: number; reason: string | null;
  status: string; decided_at: string | null; decision_note: string | null;
}
const LEAVE_REQUESTS: MockLeaveRequest[] = [
  {
    id: "lr1", employee_id: "emp2", employee_name: "Anita Verma",
    leave_type_id: "lt-cl", leave_code: "CL", leave_name_en: "Casual Leave",
    start_date: _plusDays(10), end_date: _plusDays(11), days: 2, reason: "Family function",
    status: "pending", decided_at: null, decision_note: null,
  },
];

// Payroll mock data (S3) — one finalised run + the nurse's payslip.
const _lastMonth = new Date(_today.getFullYear(), _today.getMonth(), 0); // last day of prev month
const PAYSLIP_DETAIL = {
  id: "ps1", payroll_run_id: "pr1", employee_id: "emp2", employee_name: "Anita Verma",
  period_month: _lastMonth.getMonth() + 1, period_year: _lastMonth.getFullYear(),
  total_calendar_days: 30, paid_days: 30, lop_days: 0,
  gross_paise: 3500000, deductions_paise: 260000, net_paise: 3240000,
  earnings: [
    { code: "BASIC", name_en: "Basic", name_hi: "मूल", amount_paise: 2000000 },
    { code: "HRA", name_en: "House Rent Allowance", name_hi: "मकान किराया भत्ता", amount_paise: 800000 },
    { code: "DA", name_en: "Dearness Allowance", name_hi: "महंगाई भत्ता", amount_paise: 200000 },
    { code: "SPECIAL", name_en: "Special Allowance", name_hi: "विशेष भत्ता", amount_paise: 500000 },
  ],
  deductions: [
    { code: "PF", name_en: "Provident Fund", name_hi: "भविष्य निधि", amount_paise: 240000 },
    { code: "PT", name_en: "Professional Tax", name_hi: "व्यवसाय कर", amount_paise: 20000 },
  ],
};
const PAYROLL_RUNS: Record<string, unknown>[] = [
  {
    id: "pr1", hospital_id: null, period_month: PAYSLIP_DETAIL.period_month,
    period_year: PAYSLIP_DETAIL.period_year, status: "finalised", run_date: _lastMonth.toISOString(),
    gross_total_paise: 3500000, deductions_total_paise: 260000, net_total_paise: 3240000, employee_count: 1,
  },
];

// ── Payroll anomaly fixtures (AI-assisted, HITL) ──
const PAYROLL_ANOMALIES: Record<string, Record<string, unknown>[]> = {};
function _buildAnomalies(runId: string): Record<string, unknown>[] {
  const mk = (i: number, type: string, sev: string, score: number, name: string, detail: Record<string, number | string>) =>
    ({ id: `an-${runId}-${i}`, payroll_run_id: runId, payslip_id: `ps${i}`, employee_id: `emp${i}`, employee_name: name, anomaly_type: type, severity: sev, score, detail, status: "flagged", reviewed_at: null });
  return [
    mk(1, "net_pay_swing", "high", 0.6, "Asha Verma", { net_paise: 8000000, previous_net_paise: 5000000, pct_change: 0.6, period: "2026-03", previous_period: "2026-02" }),
    mk(2, "negative_net", "high", 100, "Bhanu Kumar", { net_paise: -100, period: "2026-03" }),
    mk(3, "missing_deductions", "medium", 1, "Chetan Rao", { gross_paise: 4000000, period: "2026-03" }),
    mk(4, "net_pay_outlier", "low", 2.7, "Divya Singh", { net_paise: 1200000, peer_mean_paise: 5200000, z_score: -2.7, period: "2026-03" }),
  ];
}

// ── Credentialing & Privileging fixtures (P3.S1) ──
const CRED_PRIVILEGES: Record<string, unknown>[] = [
  { id: "priv1", code: "ADM-ICU", name_en: "Admit & manage ICU patients", name_hi: "आईसीयू रोगियों को भर्ती करें", category: "admission", description: null, department_id: null, specialty_id: null, is_active: true },
  { id: "priv2", code: "SURG-APPEND", name_en: "Perform appendectomy", name_hi: "अपेंडेक्टॉमी करें", category: "surgical", description: null, department_id: null, specialty_id: null, is_active: true },
  { id: "priv3", code: "PROC-CVLINE", name_en: "Central line insertion", name_hi: "सेंट्रल लाइन डालना", category: "procedural", description: null, department_id: null, specialty_id: null, is_active: true },
];
const CRED_RECORDS: Record<string, unknown>[] = [
  { id: "cr1", employee_id: "emp2", employee_name: "Anita Verma", employee_code: "REG-0013", status: "verified", verified_qualifications: ["B.Sc Nursing"], primary_source_verified: true, notes: null, reviewed_by: "u-hr", reviewed_at: "2026-01-10T00:00:00Z", valid_until: "2028-01-10", days_to_expiry: 574 },
  { id: "cr2", employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", employee_code: "REG-0001", status: "under_review", verified_qualifications: ["MBBS", "MS"], primary_source_verified: false, notes: "Pending registration confirmation", reviewed_by: null, reviewed_at: null, valid_until: null, days_to_expiry: null },
];
const CRED_GRANTS: Record<string, unknown>[] = [
  { id: "g1", employee_id: "emp2", employee_name: "Anita Verma", privilege_id: "priv1", privilege_code: "ADM-ICU", privilege_name_en: "Admit & manage ICU patients", category: "admission", status: "granted", scope: null, requested_by: "u-hr", decided_by: "u-hr", decided_at: "2026-02-01T00:00:00Z", granted_on: "2026-02-01", expires_on: "2028-02-01", notes: null, days_to_expiry: 596 },
  { id: "g2", employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", privilege_id: "priv2", privilege_code: "SURG-APPEND", privilege_name_en: "Perform appendectomy", category: "surgical", status: "requested", scope: null, requested_by: "u-hr", decided_by: null, decided_at: null, granted_on: null, expires_on: null, notes: null, days_to_expiry: null },
];

// ── Clinical rostering fixtures (P3.S2) ──
const ROSTER_REQUIREMENTS: Record<string, unknown>[] = [
  { id: "req1", department_id: "dept-icu", department_name_en: "ICU", shift_id: "sh-n", shift_name_en: "Night", min_total: 2, min_nurses: 0, min_doctors: 1, required_privilege_id: "priv1", required_privilege_name_en: "Admit & manage ICU patients", notes: "24×7 ICU cover", is_active: true },
  { id: "req2", department_id: "dept-icu", department_name_en: "ICU", shift_id: "sh-e", shift_name_en: "Evening", min_total: 1, min_nurses: 0, min_doctors: 0, required_privilege_id: "priv2", required_privilege_name_en: "Perform appendectomy", notes: "On-call surgical cover", is_active: true },
];
const ROSTER_SAFETY: Record<string, unknown>[] = [
  { shift_id: "sh-e", shift_name_en: "Evening", start_time: "16:00:00", end_time: "00:00:00", assigned_total: 1, assigned_nurses: 0, assigned_doctors: 1, min_total: 1, min_nurses: 0, min_doctors: 0, required_privilege_id: "priv2", required_privilege_name_en: "Perform appendectomy", required_privilege_covered: false, status: "unsafe", issues: ["No clinician on duty holds 'Perform appendectomy'"], entries: [{ assignment_id: "a1", employee_id: "emp1", employee_name: "Dr. Anil Tiwari", is_nurse: false, is_doctor: true }] },
  { shift_id: "sh-n", shift_name_en: "Night", start_time: "00:00:00", end_time: "08:00:00", assigned_total: 2, assigned_nurses: 0, assigned_doctors: 2, min_total: 2, min_nurses: 0, min_doctors: 1, required_privilege_id: "priv1", required_privilege_name_en: "Admit & manage ICU patients", required_privilege_covered: true, status: "safe", issues: [], entries: [{ assignment_id: "a2", employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", is_nurse: false, is_doctor: true }, { assignment_id: "a3", employee_id: "emp3", employee_name: "Dr. Meera Nair", is_nurse: false, is_doctor: true }] },
];

// ── ESS notification fixtures (P3.S5) ──
const ESS_NOTIFICATIONS: Record<string, unknown>[] = [
  { id: "esn1", event_type: "license_expiring", channel: "in_app", title_en: "Licence expiring soon", title_hi: "लाइसेंस जल्द समाप्त", message_en: "Your NMC registration expires in 18 days. Please renew.", message_hi: "आपका NMC पंजीकरण 18 दिन में समाप्त होगा। कृपया नवीनीकरण करें।", status: "sent", sent_at: "2026-06-16T04:00:00Z", read_at: null, action_url: "/employee/profile", metadata: null, created_at: "2026-06-16T04:00:00Z" },
  { id: "esn2", event_type: "payslip_ready", channel: "in_app", title_en: "Payslip ready", title_hi: "वेतन पर्ची तैयार", message_en: "Your payslip for 05/2026 is now available.", message_hi: "05/2026 के लिए आपकी वेतन पर्ची अब उपलब्ध है।", status: "sent", sent_at: "2026-06-15T06:00:00Z", read_at: null, action_url: "/employee/payslips", metadata: null, created_at: "2026-06-15T06:00:00Z" },
  { id: "esn3", event_type: "cme_shortfall", channel: "in_app", title_en: "CME credits below renewal target", title_hi: "सीएमई क्रेडिट नवीनीकरण लक्ष्य से कम", message_en: "You are 12 CME credits short of the renewal target.", message_hi: "आप नवीनीकरण लक्ष्य से 12 सीएमई क्रेडिट कम हैं।", status: "read", sent_at: "2026-06-10T04:00:00Z", read_at: "2026-06-11T08:00:00Z", action_url: "/employee/credentials", metadata: null, created_at: "2026-06-10T04:00:00Z" },
];

// ── On-call & CME fixtures (P3.S3) ──
const ONCALL_ROTA: Record<string, unknown>[] = [
  { id: "oc1", department_id: "dept-icu", department_name_en: "ICU", employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", date: "2026-06-16", role: "primary", contact_phone: "9000000001", notes: null },
  { id: "oc2", department_id: "dept-icu", department_name_en: "ICU", employee_id: "emp3", employee_name: "Dr. Meera Nair", date: "2026-06-16", role: "backup", contact_phone: "9000000002", notes: null },
];
const CME_SUMMARY = {
  employee_id: "emp1", employee_name: "Dr. Rajesh Sharma",
  window_from: "2025-06-16", window_to: "2026-06-16",
  total_credits: 33, required_credits: 30, eligible: true, shortfall: 0,
  records: [
    { id: "cme1", employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", title: "Critical Care Update 2026", provider: "Indian Society of CCM", category: "conference", credits: 18, activity_date: "2026-05-07", license_type: "nmc", certificate_url: null, is_verified: true },
    { id: "cme2", employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", title: "Ventilator Management Workshop", provider: "Regency Academy", category: "workshop", credits: 15, activity_date: "2026-02-16", license_type: "nmc", certificate_url: null, is_verified: true },
  ],
};

// ── Locum fixtures (P3.S4) ──
const LOCUM_ENGAGEMENTS: Record<string, unknown>[] = [
  { id: "le1", employee_id: "locA", employee_name: "Dr. Sameer Khan (Locum)", department_id: "dept-icu", department_name_en: "ICU", agency: "MedStaff Locums", start_date: "2026-06-09", end_date: null, rate_basis: "per_shift", rate_paise: 800000, status: "active", notes: null, activated_at: "2026-06-09T00:00:00Z", credentialed: true, sessions_count: 2, total_payable_paise: 1600000, unpaid_paise: 1600000 },
  { id: "le2", employee_id: "locB", employee_name: "Dr. Priya Das (Locum)", department_id: null, department_name_en: null, agency: "Apollo Bridge Staffing", start_date: "2026-06-19", end_date: null, rate_basis: "per_day", rate_paise: 1200000, status: "proposed", notes: null, activated_at: null, credentialed: false, sessions_count: 0, total_payable_paise: 0, unpaid_paise: 0 },
];
const LOCUM_SESSIONS: Record<string, unknown>[] = [
  { id: "ls1", engagement_id: "le1", date: "2026-06-15", units: 1, amount_paise: 800000, notes: null, is_paid: false },
  { id: "ls2", engagement_id: "le1", date: "2026-06-12", units: 1, amount_paise: 800000, notes: null, is_paid: false },
];

// ── NABH HRM evidence fixtures (A3) ──
const NABH_SUMMARY = {
  generated_at: "2026-06-17T09:00:00Z", hospital_id: null, department_id: null,
  total_staff: 14, clinical_staff: 13, readiness_score: 78, staff_with_gaps: 4,
  elements: [
    { code: "HRM.1", applies_to: "all", compliant: 12, attention: 2, gap: 0, applicable: 14, not_applicable: 0 },
    { code: "HRM.9", applies_to: "all", compliant: 9, attention: 3, gap: 2, applicable: 14, not_applicable: 0 },
    { code: "HRM.CRED", applies_to: "clinical", compliant: 7, attention: 1, gap: 5, applicable: 13, not_applicable: 1 },
    { code: "HRM.PRIV", applies_to: "clinical", compliant: 7, attention: 1, gap: 5, applicable: 13, not_applicable: 1 },
    { code: "HRM.LIC", applies_to: "clinical", compliant: 9, attention: 3, gap: 1, applicable: 13, not_applicable: 1 },
    { code: "HRM.5", applies_to: "clinical", compliant: 6, attention: 4, gap: 3, applicable: 13, not_applicable: 1 },
  ],
  gaps: [
    { employee_id: "emp3", employee_code: "REG-0009", employee_name: "Dr. Meera Nair", gap_codes: ["HRM.CRED", "HRM.PRIV", "HRM.5"], gap_count: 3 },
    { employee_id: "emp4", employee_code: "REG-0010", employee_name: "Dr. Arjun Rao", gap_codes: ["HRM.CRED", "HRM.PRIV"], gap_count: 2 },
    { employee_id: "emp5", employee_code: "REG-0011", employee_name: "Dr. Kavita Singh", gap_codes: ["HRM.LIC"], gap_count: 1 },
    { employee_id: "emp6", employee_code: "REG-0012", employee_name: "Dr. Sanjay Gupta", gap_codes: ["HRM.9"], gap_count: 1 },
  ],
};

function _nabhEvidence(employeeId: string) {
  // emp3 is a deliberately gappy clinician; everyone else is broadly compliant.
  const gappy = employeeId === "emp3";
  const el = (code: string, status: string, applicable: boolean, metrics: Record<string, unknown>) =>
    ({ code, status, applicable, metrics });
  const elements = gappy
    ? [
        el("HRM.1", "compliant", true, { present: 8, total: 8, missing: [] }),
        el("HRM.9", "attention", true, { immunization_count: 2, immunizations: ["Hepatitis B", "COVID-19"], last_health_check: null, health_check_age_days: null }),
        el("HRM.CRED", "gap", true, { has_current_verified: false, latest_status: null, days_to_expiry: null, record_count: 0 }),
        el("HRM.PRIV", "gap", true, { granted_count: 0, requested_count: 0, total: 0 }),
        el("HRM.LIC", "compliant", true, { total: 1, active: 1, expiring: 0, expired: 0, next_expiry: "2027-02-10" }),
        el("HRM.5", "gap", true, { total_credits: 0, required_credits: 30, shortfall: 30, eligible: false }),
      ]
    : [
        el("HRM.1", "compliant", true, { present: 8, total: 8, missing: [] }),
        el("HRM.9", "compliant", true, { immunization_count: 3, immunizations: ["Hepatitis B", "Tetanus", "COVID-19"], last_health_check: "2026-02-01", health_check_age_days: 136 }),
        el("HRM.CRED", "compliant", true, { has_current_verified: true, latest_status: "verified", days_to_expiry: 300, record_count: 1 }),
        el("HRM.PRIV", "compliant", true, { granted_count: 2, requested_count: 1, total: 3 }),
        el("HRM.LIC", "attention", true, { total: 1, active: 0, expiring: 1, expired: 0, next_expiry: "2026-07-12" }),
        el("HRM.5", "compliant", true, { total_credits: 33, required_credits: 30, shortfall: 0, eligible: true }),
      ];
  const applicable = elements.filter((e) => e.status !== "not_applicable");
  const compliant = applicable.filter((e) => e.status === "compliant").length;
  const attention = applicable.filter((e) => e.status === "attention").length;
  const gap = applicable.filter((e) => e.status === "gap").length;
  return {
    employee_id: employeeId, employee_code: gappy ? "REG-0009" : "REG-0001",
    employee_name: gappy ? "Dr. Meera Nair" : "Dr. Rajesh Sharma",
    department: "ICU", designation: "Consultant", hospital: "Regency Hospital, Kanpur",
    is_clinical: true, generated_at: "2026-06-17T09:00:00Z", elements,
    score: Math.round((compliant / applicable.length) * 100),
    applicable_count: applicable.length, compliant_count: compliant,
    attention_count: attention, gap_count: gap,
    readiness: gap ? "action_required" : attention ? "minor_gaps" : "ready",
  };
}

// ── Recruitment / ATS fixtures (first AI feature) ──
const REQUISITIONS: Record<string, unknown>[] = [
  { id: "req1", hospital_id: "hosp-kanpur", department_id: null, designation_id: null, title: "Staff Nurse — ICU", description: "24×7 ICU cover, NABH ward.", employment_type: "full_time", openings: 3, status: "open", candidate_count: 2 },
  { id: "req2", hospital_id: "hosp-lucknow", department_id: null, designation_id: null, title: "Consultant — Cardiology", description: "Interventional cardiology.", employment_type: "consultant", openings: 1, status: "open", candidate_count: 1 },
];
const CANDIDATES: Record<string, unknown>[] = [
  { id: "cand1", requisition_id: "req1", full_name: "Anita Verma", email: null, phone: null, source: "portal", resume_text: "Anita Verma\nanita.verma@example.com\n+91 9876543210\n\nStaff Nurse with 6 years of experience in ICU and emergency care.\nSkills: BLS, ACLS, triage, ventilator, infection control.\nQualifications: BSc Nursing, GNM. NABH-trained.", status: "applied", ai_draft: null, ai_draft_status: "none", parsed_data: null, parsed_at: null, reviewed_at: null },
  { id: "cand2", requisition_id: "req1", full_name: "Rakesh Kumar", email: "rakesh.k@example.com", phone: null, source: "referral", resume_text: "Rakesh Kumar — Staff Nurse\n4 years experience, dialysis and wound care.\nGNM. BLS certified.", status: "screening", ai_draft: null, ai_draft_status: "none", parsed_data: null, parsed_at: null, reviewed_at: null },
  { id: "cand3", requisition_id: "req2", full_name: "Dr. Sunita Rao", email: null, phone: null, source: "portal", resume_text: "Dr Sunita Rao\nsunita.rao@example.com\nConsultant Cardiologist, 12 years experience.\nMBBS, MD, DM Cardiology. Skills: cardiology, ICU.", status: "applied", ai_draft: null, ai_draft_status: "none", parsed_data: null, parsed_at: null, reviewed_at: null },
];

/** Deterministic demo resume parse — mirrors the backend DemoClient offline path. */
function _demoParse(resumeText: string): Record<string, unknown> {
  const text = resumeText || "";
  const vocab = ["ICU", "BLS", "ACLS", "triage", "ventilator", "dialysis", "wound care", "infection control", "cardiology", "nursing", "NABH"];
  const quals = ["MBBS", "MD", "MS", "DM", "DNB", "BSc Nursing", "GNM", "ANM", "B.Pharm"];
  const email = text.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/)?.[0] ?? null;
  const phone = text.match(/(?:\+?91[-\s]?)?[6-9]\d{9}/)?.[0] ?? null;
  const exp = text.match(/(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)/i)?.[1];
  const firstLine = text.split("\n").map((l) => l.trim()).find((l) => l && !l.includes("@") && !/\d{6}/.test(l));
  return {
    full_name: firstLine ?? null,
    email,
    phone,
    current_title: /nurse/i.test(text) ? "Staff Nurse" : /consultant/i.test(text) ? "Consultant" : null,
    experience_years: exp ? Number(exp) : null,
    skills: vocab.filter((s) => text.toLowerCase().includes(s.toLowerCase())),
    qualifications: quals.filter((q) => text.toLowerCase().includes(q.toLowerCase())),
    summary: `Candidate with ${exp ?? "relevant"} years of experience.`,
  };
}

// ── HR Copilot fixtures (advisory, read-only AI) ──
const COPILOT_CONTEXT = {
  headcount: { total_active: 13, clinical: 12, non_clinical: 1 },
  licences: {
    expiring_soon: 2, expired: 0,
    examples: [
      { employee: "Anita Verma", license_type: "nursing_council", expires_on: "2026-07-12", days_left: 25 },
      { employee: "Dr. Rajesh Sharma", license_type: "nmc", expires_on: "2026-07-05", days_left: 18 },
    ],
  },
  credentialing: { pending_review: 1 },
  nabh_hrm: { readiness_score: 78, staff_with_gaps: 4 },
  recruitment: { open_requisitions: 2, active_candidates: 3 },
  leave: { pending_requests: 2 },
};

/** Deterministic grounded copilot answer — mirrors the backend DemoClient. */
function _copilotAnswer(question: string): string {
  const q = question.toLowerCase();
  const x = COPILOT_CONTEXT;
  if (/licen|expir|renew|registrat|nmc|council/.test(q)) {
    const names = x.licences.examples.map((e) => `${e.employee} (${e.license_type.toUpperCase()}, ${e.days_left}d)`).join(", ");
    return `${x.licences.expiring_soon} licence(s) expire within 30 days. Soonest: ${names}. Open HR → Employees → Credentials to act on these.`;
  }
  if (/nabh|complian|audit|readiness|accredit|hrm/.test(q))
    return `NABH HRM readiness is ${x.nabh_hrm.readiness_score}% across staff in scope; ${x.nabh_hrm.staff_with_gaps} staff have at least one open gap. See HR → NABH Evidence for the breakdown.`;
  if (/credential|privile|verif/.test(q))
    return `${x.credentialing.pending_review} credentialing dossier(s) are awaiting review. Verify them in HR → Credentialing.`;
  if (/recruit|candidate|hir|requisition|vacanc|resume/.test(q))
    return `There are ${x.recruitment.open_requisitions} open requisition(s) and ${x.recruitment.active_candidates} candidate(s) in the pipeline. Manage them — and AI-parse resumes — in HR → Recruitment.`;
  if (/leave/.test(q))
    return `${x.leave.pending_requests} leave request(s) are pending approval. Approve or reject them in HR → Leave.`;
  if (/headcount|how many|staff|nurse|doctor|employee|strength/.test(q))
    return `Current active headcount is ${x.headcount.total_active} (${x.headcount.clinical} clinical, ${x.headcount.non_clinical} non-clinical).`;
  return `Here is a quick read: ${x.headcount.total_active} active staff (${x.headcount.clinical} clinical); ${x.licences.expiring_soon} licence(s) expiring within 30 days; NABH HRM readiness ${x.nabh_hrm.readiness_score}%. Ask me about licences, NABH readiness, credentialing, recruitment or leave.`;
}

// ── Performance / PMS fixtures (Phase 2) ──
const PMS_CYCLES: Record<string, unknown>[] = [
  { id: "cy1", name: "FY25-26 Annual Appraisal", period_label: "FY25-26", status: "active", starts_on: null, ends_on: null, appraisal_count: 1 },
];
const PMS_APPRAISALS: Record<string, any>[] = [
  {
    id: "ap1", cycle_id: "cy1", employee_id: "emp2", employee_name: "Anita Verma", manager_id: null,
    status: "self_review", self_rating: null, self_comments: null, self_submitted_at: null,
    manager_rating: null, manager_comments: null, overall_rating: null, finalized_at: null,
    ai_summary_draft: null, ai_summary_status: "none",
    goals: [
      { id: "g1", title: "Patient safety & infection control", description: null, weight: 2, self_rating: null, manager_rating: null, comments: null },
      { id: "g2", title: "Teamwork & shift handovers", description: null, weight: 1, self_rating: null, manager_rating: null, comments: null },
    ],
  },
];
function _findAppraisal(id: string) { return PMS_APPRAISALS.find((a) => a.id === id); }

// ── Training / L&D fixtures (Phase 2) ──
const LND_COURSES: Record<string, any>[] = [
  { id: "co1", title: "Fire Safety & BLS", category: "safety", description: null, is_mandatory: true, validity_days: 365, is_active: true },
  { id: "co2", title: "DPDP & Data Privacy", category: "compliance", description: null, is_mandatory: true, validity_days: 365, is_active: true },
];
const LND_SESSIONS: Record<string, any>[] = [
  { id: "se1", course_id: "co1", course_title: "Fire Safety & BLS", scheduled_on: "2026-07-01", faculty: "Dr Rao", venue: "Auditorium", capacity: 40, status: "scheduled" },
];
const LND_RECORDS: Record<string, any>[] = [
  { id: "re1", employee_id: "emp2", employee_name: "Anita Verma", course_id: "co1", session_id: "se1", course_title: "Fire Safety & BLS", is_mandatory: true, status: "nominated", completed_on: null, expires_on: null, expired: false, score: null },
];
function _findRecord(id: string) { return LND_RECORDS.find((r) => r.id === id); }

// ── Onboarding fixtures (Phase 2) ──
const ONB_DEFAULT_TASKS = [
  ["Aadhaar card", "document", "candidate", true],
  ["PAN card", "document", "candidate", true],
  ["Highest qualification certificate", "document", "candidate", true],
  ["Passport-size photograph", "document", "candidate", true],
  ["Cancelled cheque / bank details", "document", "candidate", true],
  ["Previous experience / relieving letter", "document", "candidate", false],
  ["Personal details form", "form", "candidate", true],
  ["Email & system access", "it_setup", "hr", true],
  ["Induction orientation", "orientation", "hr", true],
] as const;
function _onbTasks(caseId: string): Record<string, any>[] {
  return ONB_DEFAULT_TASKS.map(([title, category, assignee, is_required], i) => ({
    id: `${caseId}-t${i}`, case_id: caseId, title, category, assignee, is_required,
    status: "pending", document_name: null, review_note: null, order_index: i,
  }));
}
function _onbProgress(tasks: Record<string, any>[]) {
  const required = tasks.filter((t) => t.is_required);
  const verified = required.filter((t) => t.status === "verified");
  const pct = required.length ? Math.round((verified.length / required.length) * 100) : 100;
  return { required_total: required.length, verified_count: verified.length, percent: pct, ready_to_complete: required.length > 0 && verified.length === required.length };
}
const ONB_CASES: Record<string, any>[] = (() => {
  const tasks = _onbTasks("onb1");
  tasks.forEach((t, i) => { if (i < 3 && t.is_required) t.status = "verified"; });
  return [{
    id: "onb1", full_name: "Meera Joshi", email: "meera@example.com", phone: "9000000000",
    designation_title: "Staff Nurse", department_id: null, hospital_id: "h1", join_date: "2026-07-01",
    employment_type: "full_time", status: "in_progress", employee_id: null, notes: null,
    tasks, progress: _onbProgress(tasks),
  }];
})();
function _findCase(id: string) { return ONB_CASES.find((c) => c.id === id); }
function _findTask(id: string) {
  for (const c of ONB_CASES) { const t = c.tasks.find((x: any) => x.id === id); if (t) return { task: t, kase: c }; }
  return null;
}
function _refreshProgress(c: Record<string, any>) { c.progress = _onbProgress(c.tasks); }

// ── Reimbursement fixtures (Phase 2) — money is paise ──
const REIM_CLAIMS: Record<string, any>[] = [
  {
    id: "rc1", employee_id: "emp2", employee_name: "Anita Verma", hospital_id: "h1",
    category: "travel", title: "Client site visit — Lucknow", description: null,
    total_paise: 75000, approved_paise: null, status: "submitted",
    submitted_at: "2026-06-10T09:00:00Z", review_note: null, paid_at: null, payment_ref: null,
    items: [
      { id: "ri1", expense_date: "2026-06-08", description: "Taxi", amount_paise: 45000, receipt_name: "taxi.pdf" },
      { id: "ri2", expense_date: "2026-06-08", description: "Lunch", amount_paise: 30000, receipt_name: null },
    ],
  },
];
function _findClaim(id: string) { return REIM_CLAIMS.find((c) => c.id === id); }

// ── Loan fixtures (Phase 2) — money is paise ──
const LOANS: Record<string, any>[] = [
  {
    id: "ln1", employee_id: "emp2", employee_name: "Anita Verma", hospital_id: "h1",
    loan_type: "salary_advance", principal_paise: 1200000, interest_rate: 0, tenure_months: 6,
    emi_paise: 0, total_payable_paise: 0, outstanding_paise: 0, reason: "Festival advance",
    status: "requested", review_note: null, disbursed_at: null, repayments: [],
  },
];
function _findLoan(id: string) { return LOANS.find((l) => l.id === id); }
function _findRepayment(id: string) {
  for (const l of LOANS) { const r = l.repayments.find((x: any) => x.id === id); if (r) return { rep: r, loan: l }; }
  return null;
}

// ── Exit + auto-FnF fixtures (Phase 2) — money is paise ──
const EXIT_DEPTS = ["Reporting Manager", "IT / Systems", "Finance / Accounts", "Assets / Administration", "Library / Records", "Human Resources"];
function _exitClearance(caseId: string): Record<string, any>[] {
  return EXIT_DEPTS.map((d, i) => ({ id: `${caseId}-cl${i}`, department: d, status: "pending", note: null, order_index: i }));
}
function _exitComplete(items: Record<string, any>[]) { return items.length > 0 && items.every((i) => i.status === "cleared"); }
const EXIT_CASES: Record<string, any>[] = (() => {
  const items = _exitClearance("ex1");
  return [{
    id: "ex1", employee_id: "emp2", employee_name: "Anita Verma", hospital_id: "h1",
    exit_type: "resignation", reason: "New opportunity", notice_date: "2026-06-01", last_working_day: "2026-06-30",
    status: "clearance", settlement_status: "pending",
    final_salary_paise: 0, leave_encashment_paise: 0, gratuity_paise: 0, bonus_paise: 0,
    reimbursement_payable_paise: 0, loan_recovery_paise: 0, notice_recovery_paise: 0, other_deduction_paise: 0,
    gross_settlement_paise: 0, net_settlement_paise: 0, settlement_note: null, settled_at: null,
    clearance_complete: false, clearance_items: items,
  }];
})();
function _findExit(id: string) { return EXIT_CASES.find((c) => c.id === id); }
function _findClearance(id: string) {
  for (const c of EXIT_CASES) { const it = c.clearance_items.find((x: any) => x.id === id); if (it) return { item: it, kase: c }; }
  return null;
}

// ── Attrition-risk fixtures (Phase 2 — AI + HITL) ──
const ATTR_RISKS: Record<string, any>[] = [
  {
    id: "ar1", employee_id: "emp3", employee_name: "Rahul Singh", hospital_id: "h1",
    score: 75, band: "high", factors: ["Low recent appraisal rating (2.2)", "Outstanding loan / financial obligation", "Mandatory training lapsed"],
    recommended_action: null, ai_action_status: "none", status: "open", review_note: null, last_scan_at: "2026-06-15T09:00:00Z",
  },
  {
    id: "ar2", employee_id: "emp4", employee_name: "Sneha Patel", hospital_id: "h1",
    score: 40, band: "medium", factors: ["Below-par appraisal rating (3.1)", "Early tenure (<1 year)"],
    recommended_action: null, ai_action_status: "none", status: "open", review_note: null, last_scan_at: "2026-06-15T09:00:00Z",
  },
];
function _findRisk(id: string) { return ATTR_RISKS.find((r) => r.id === id); }
function _attritionAction(r: Record<string, any>): string {
  const top = r.factors?.[0] ?? "engagement signals";
  return `${r.band[0].toUpperCase() + r.band.slice(1)}-risk — primary driver: ${top}. Suggested retention plan: 1) Schedule a 1:1 retention conversation with ${r.employee_name} within the next week. 2) Agree a clear development / growth plan tied to the next review.`;
}

function _employeeDetail(e: MockEmployee) {
  return {
    ...e,
    user_id: null, doctor_id: null, date_of_birth: null, gender: null,
    blood_group: "B+", personal_email: "staff@example.com", personal_phone: null,
    emergency_contact: null, reporting_manager_id: null, reporting_manager_name: null,
    date_of_exit: null, qualifications: [], uan: "100200300400", esic_number: null,
    pan_masked: "XXXXXX234F", aadhaar_masked: "XXXX-XXXX-9012", bank_account_masked: "XXXX2333",
    bank_ifsc: "HDFC0001234", bank_name: "HDFC Bank",
    immunizations: ["Hepatitis B", "COVID-19"], last_health_check: "2026-02-01",
    documents: [], licenses: HR_LICENSES[e.id] ?? [],
  };
}

const HR_HANDLERS = [
  http.get("/api/employee/me/dashboard", () =>
    HttpResponse.json({
      display_name: "Anita Verma", employee_code: "REG-0002",
      licenses_total: 1, licenses_expiring: 1,
      modules: [
        { key: "profile", status: "live" },
        { key: "attendance", status: "planned" },
        { key: "leave", status: "planned" },
        { key: "payslips", status: "planned" },
        { key: "licenses", status: "planned" },
        { key: "roster", status: "planned" },
      ],
    })
  ),
  http.get("/api/employee/me/profile", () => {
    const e = HR_EMPLOYEES[1];
    return HttpResponse.json({
      id: e.id, employee_code: e.employee_code, full_name: e.full_name,
      employment_type: e.employment_type, status: e.status,
      hospital_name_en: e.hospital_name_en, department_name_en: e.department_name_en,
      designation_name_en: e.designation_name_en, date_of_joining: e.date_of_joining,
      blood_group: "B+", personal_email: "anita.verma@example.com", personal_phone: null,
      licenses: HR_LICENSES[e.id] ?? [],
    });
  }),
  http.get("/api/hr/employees", ({ request }) => {
    const url = new URL(request.url);
    const q = (url.searchParams.get("q") ?? "").toLowerCase();
    const hid = url.searchParams.get("hospital_id");
    let items = HR_EMPLOYEES;
    if (hid) items = items.filter((e) => e.hospital_id === hid);
    if (q) items = items.filter((e) => e.full_name.toLowerCase().includes(q) || e.employee_code.toLowerCase().includes(q));
    return HttpResponse.json({ items, total: items.length, page: 1, size: 50 });
  }),
  http.post("/api/hr/employees", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<MockEmployee>;
    const e: MockEmployee = {
      id: `emp${HR_EMPLOYEES.length + 1}`,
      employee_code: `REG-${String(HR_EMPLOYEES.length + 1).padStart(4, "0")}`,
      full_name: body.full_name ?? "New Employee",
      employment_type: body.employment_type ?? "full_time",
      status: body.status ?? "active", is_active: true,
      hospital_id: body.hospital_id ?? "h1", hospital_name_en: "Regency Kanpur",
      department_id: body.department_id ?? null, department_name_en: null,
      designation_id: body.designation_id ?? null, designation_name_en: null,
      date_of_joining: body.date_of_joining ?? null,
    };
    HR_EMPLOYEES.push(e);
    return HttpResponse.json(_employeeDetail(e), { status: 201 });
  }),
  http.get("/api/hr/employees/:id", ({ params }) => {
    const e = HR_EMPLOYEES.find((x) => x.id === params.id);
    if (!e) return HttpResponse.json({ detail: "Employee not found" }, { status: 404 });
    return HttpResponse.json(_employeeDetail(e));
  }),
  http.patch("/api/hr/employees/:id", async ({ params, request }) => {
    const e = HR_EMPLOYEES.find((x) => x.id === params.id);
    if (!e) return HttpResponse.json({ detail: "Employee not found" }, { status: 404 });
    Object.assign(e, (await request.json().catch(() => ({}))) as object);
    return HttpResponse.json(_employeeDetail(e));
  }),
  http.get("/api/hr/departments", () => HttpResponse.json(HR_DEPARTMENTS)),
  http.get("/api/hr/designations", () => HttpResponse.json(HR_DESIGNATIONS)),

  // ── Attendance & Leave (S2) ──
  http.get("/api/employee/me/attendance", () =>
    HttpResponse.json({
      present: 18, absent: 1, late: 2, on_leave: 1, week_off: 4, holiday: 0, half_day: 0, total: 26,
      records: [
        { id: "ar1", employee_id: "emp2", date: _plusDays(-1), check_in: null, check_out: null, status: "present", source: "import", worked_minutes: 480, is_regularized: false },
        { id: "ar2", employee_id: "emp2", date: _plusDays(-2), check_in: null, check_out: null, status: "late", source: "import", worked_minutes: 450, is_regularized: false },
        { id: "ar3", employee_id: "emp2", date: _plusDays(-3), check_in: null, check_out: null, status: "on_leave", source: "manual", worked_minutes: null, is_regularized: false },
      ],
    })
  ),
  http.get("/api/employee/me/roster", () => HttpResponse.json([])),
  http.get("/api/employee/me/leave/balances", () =>
    HttpResponse.json([
      { leave_type_id: "lt-cl", code: "CL", name_en: "Casual Leave", year: 2026, allocated: 12, used: 3, balance: 9 },
      { leave_type_id: "lt-sl", code: "SL", name_en: "Sick Leave", year: 2026, allocated: 12, used: 1, balance: 11 },
      { leave_type_id: "lt-pl", code: "PL", name_en: "Privilege Leave", year: 2026, allocated: 18, used: 5, balance: 13 },
    ])
  ),
  http.get("/api/employee/me/leave/requests", () => HttpResponse.json(LEAVE_REQUESTS)),
  http.post("/api/employee/me/leave/requests", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, string>;
    const req = {
      id: `lr${LEAVE_REQUESTS.length + 1}`, employee_id: "emp2", employee_name: "Anita Verma",
      leave_type_id: b.leave_type_id ?? "lt-cl", leave_code: "CL", leave_name_en: "Casual Leave",
      start_date: b.start_date, end_date: b.end_date, days: 1, reason: b.reason ?? null,
      status: "pending", decided_at: null, decision_note: null,
    };
    LEAVE_REQUESTS.unshift(req);
    return HttpResponse.json(req, { status: 201 });
  }),
  http.post("/api/employee/me/leave/requests/:id/cancel", ({ params }) => {
    const r = LEAVE_REQUESTS.find((x) => x.id === params.id);
    if (r) r.status = "cancelled";
    return HttpResponse.json(r ?? {});
  }),
  http.get("/api/hr/leave/requests", () =>
    HttpResponse.json(LEAVE_REQUESTS.filter((r) => r.status === "pending"))
  ),
  http.post("/api/hr/leave/requests/:id/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    const r = LEAVE_REQUESTS.find((x) => x.id === params.id);
    if (r) r.status = b.action === "approve" ? "approved" : "rejected";
    return HttpResponse.json(r ?? {});
  }),

  // ── Payroll (S3) ──
  http.get("/api/employee/me/payslips", () =>
    HttpResponse.json([{
      id: PAYSLIP_DETAIL.id, payroll_run_id: PAYSLIP_DETAIL.payroll_run_id,
      employee_id: PAYSLIP_DETAIL.employee_id, employee_name: PAYSLIP_DETAIL.employee_name,
      period_month: PAYSLIP_DETAIL.period_month, period_year: PAYSLIP_DETAIL.period_year,
      gross_paise: PAYSLIP_DETAIL.gross_paise, deductions_paise: PAYSLIP_DETAIL.deductions_paise,
      net_paise: PAYSLIP_DETAIL.net_paise, paid_days: PAYSLIP_DETAIL.paid_days, lop_days: PAYSLIP_DETAIL.lop_days,
    }])
  ),
  http.get("/api/employee/me/payslips/:id", () => HttpResponse.json(PAYSLIP_DETAIL)),
  http.get("/api/hr/payroll/runs", () => HttpResponse.json(PAYROLL_RUNS)),
  // ── Payroll anomaly detection (AI-assisted, HITL) ──
  http.post("/api/hr/payroll/runs/:id/anomalies/scan", ({ params }) => {
    const runId = String(params.id);
    PAYROLL_ANOMALIES[runId] = _buildAnomalies(runId);
    const list = PAYROLL_ANOMALIES[runId];
    const counts = { high: 0, medium: 0, low: 0 } as Record<string, number>;
    list.forEach((a) => { counts[String(a.severity)] += 1; });
    return HttpResponse.json({
      run_id: runId, period: "2026-03", scanned_payslips: 4, flagged: list.length,
      severity_counts: counts,
      summary: `Detected ${list.length} anomaly(ies) for 2026-03: ${counts.high} high, ${counts.medium} medium, ${counts.low} low. Review the high-severity items first (negative net or large month-on-month swings).`,
      anomalies: list,
    });
  }),
  http.get("/api/hr/payroll/runs/:id/anomalies", ({ params }) =>
    HttpResponse.json(PAYROLL_ANOMALIES[String(params.id)] ?? [])
  ),
  http.post("/api/hr/payroll/anomalies/:id/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    let found: Record<string, unknown> | undefined;
    for (const list of Object.values(PAYROLL_ANOMALIES)) {
      found = list.find((a) => a.id === params.id);
      if (found) break;
    }
    if (found && b.action) {
      found.status = b.action === "acknowledge" ? "acknowledged" : "dismissed";
      found.reviewed_at = new Date().toISOString();
    }
    return HttpResponse.json(found ?? {});
  }),
  http.post("/api/hr/payroll/runs", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as { period_month?: number; period_year?: number };
    const exists = PAYROLL_RUNS.some(
      (r) => r.period_month === b.period_month && r.period_year === b.period_year,
    );
    if (exists) return HttpResponse.json({ detail: "Payroll already exists for this period" }, { status: 400 });
    const run = {
      id: `pr${PAYROLL_RUNS.length + 1}`, hospital_id: null,
      period_month: b.period_month, period_year: b.period_year, status: "draft",
      run_date: new Date().toISOString(), gross_total_paise: 3500000,
      deductions_total_paise: 260000, net_total_paise: 3240000, employee_count: 1,
    };
    PAYROLL_RUNS.unshift(run);
    return HttpResponse.json(run, { status: 201 });
  }),
  http.post("/api/hr/payroll/runs/:id/finalise", ({ params }) => {
    const r = PAYROLL_RUNS.find((x) => x.id === params.id);
    if (r) r.status = "finalised";
    return HttpResponse.json(r ?? {});
  }),
  http.get("/api/hr/payroll/runs/:id/payslips", () =>
    HttpResponse.json([{
      id: PAYSLIP_DETAIL.id, payroll_run_id: PAYSLIP_DETAIL.payroll_run_id,
      employee_id: PAYSLIP_DETAIL.employee_id, employee_name: PAYSLIP_DETAIL.employee_name,
      period_month: PAYSLIP_DETAIL.period_month, period_year: PAYSLIP_DETAIL.period_year,
      gross_paise: PAYSLIP_DETAIL.gross_paise, deductions_paise: PAYSLIP_DETAIL.deductions_paise,
      net_paise: PAYSLIP_DETAIL.net_paise, paid_days: PAYSLIP_DETAIL.paid_days, lop_days: PAYSLIP_DETAIL.lop_days,
    }])
  ),
  http.get("/api/hr/payroll/payslips/:id", () => HttpResponse.json(PAYSLIP_DETAIL)),

  // ── Statutory (S4) ──
  http.get("/api/hr/payroll/runs/:id/statutory", ({ params }) =>
    HttpResponse.json({
      run_id: params.id, period_month: PAYSLIP_DETAIL.period_month,
      period_year: PAYSLIP_DETAIL.period_year, employee_count: 1,
      items: [
        { code: "PF", name_en: "Provident Fund", employee_paise: 240000, employer_paise: 240000 },
        { code: "ESIC", name_en: "ESIC", employee_paise: 0, employer_paise: 0 },
        { code: "PT", name_en: "Professional Tax", employee_paise: 0, employer_paise: 0 },
        { code: "LWF", name_en: "Labour Welfare Fund", employee_paise: 0, employer_paise: 0 },
      ],
    })
  ),
  http.get("/api/hr/payroll/runs/:id/ecr", () =>
    HttpResponse.text(
      "#~UAN\tName\tGross\tEPFWages\tEE_Share\tER_Share\n100200300400\tAnita Verma\t3500000\t3500000\t240000\t240000\n",
    )
  ),
  http.get("/api/hr/payroll/statutory-config", () =>
    HttpResponse.json([
      { id: "sc1", statute: "pf", state: null, label: "EPF — central (12%)", params: {}, effective_from: "2024-04-01", is_active: true },
      { id: "sc2", statute: "esic", state: null, label: "ESIC — central", params: {}, effective_from: "2024-04-01", is_active: true },
      { id: "sc3", statute: "pt", state: "Maharashtra", label: "PT — Maharashtra (sample)", params: {}, effective_from: "2024-04-01", is_active: true },
    ])
  ),

  // ── TDS / Form 16 / 24Q (S4.1) ──
  http.get("/api/employee/me/form16", () =>
    HttpResponse.json({
      employee_id: "emp2", employee_name: "Anita Verma", pan_masked: "XXXXXX234F",
      financial_year: "2025-26", tax_regime: "new", months: 3,
      gross_paise: 10500000, deductions_paise: 720000, pf_paise: 720000, tds_paise: 0,
      net_paise: 9780000,
    })
  ),
  http.get("/api/hr/payroll/form16/:id", ({ params }) =>
    HttpResponse.json({
      employee_id: params.id, employee_name: "Anita Verma", pan_masked: "XXXXXX234F",
      financial_year: "2025-26", tax_regime: "new", months: 3,
      gross_paise: 10500000, deductions_paise: 720000, pf_paise: 720000, tds_paise: 0,
      net_paise: 9780000,
    })
  ),
  http.get("/api/hr/payroll/24q", ({ request }) => {
    const q = new URL(request.url).searchParams.get("quarter") ?? "1";
    return HttpResponse.json({
      financial_year: "2025-26", quarter: Number(q), total_tds_paise: 2275000,
      deductees: [
        { employee_id: "emp1", employee_name: "Dr. Rajesh Sharma", tds_paise: 2275000 },
      ],
    });
  }),

  // ── Statutory file exports (S4.2) — plain text / CSV ──
  http.get("/api/hr/payroll/runs/:id/esic", () =>
    HttpResponse.text("IP Number,IP Name,No of Days,Total Monthly Wages,Reason Code,Last Working Day\n3100000000,Anita Verma,30,35000,0,\n")
  ),
  http.get("/api/hr/payroll/24q/export", () =>
    HttpResponse.text("PAN,Deductee Name,Amount Paid,Total Deductions,TDS Deducted\nXXXXXX234F,Dr. Rajesh Sharma,360000,30000,22750\n")
  ),
  http.get("/api/hr/payroll/form16/:id/partb", () =>
    HttpResponse.text("FORM 16 — PART B (computation summary)  [VERIFY / not a TRACES Part-A certificate]\nGross salary paid : Rs 4,20,000\n")
  ),
  http.get("/api/employee/me/form16/partb", () =>
    HttpResponse.text("FORM 16 — PART B (computation summary)  [VERIFY / not a TRACES Part-A certificate]\nEmployee : Anita Verma\n")
  ),

  // ── Credentialing & Privileging (P3.S1) ──
  http.get("/api/hr/credentialing/privileges", () => HttpResponse.json(CRED_PRIVILEGES)),
  http.post("/api/hr/credentialing/privileges", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, string>;
    const p = {
      id: `priv${CRED_PRIVILEGES.length + 1}`, code: (b.code ?? "NEW").toUpperCase(),
      name_en: b.name_en ?? "New privilege", name_hi: b.name_hi ?? null,
      category: b.category ?? "other", description: b.description ?? null,
      department_id: null, specialty_id: null, is_active: true,
    };
    CRED_PRIVILEGES.unshift(p);
    return HttpResponse.json(p, { status: 201 });
  }),
  http.get("/api/hr/credentialing/records", () => HttpResponse.json(CRED_RECORDS)),
  http.post("/api/hr/credentialing/records/:id/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    const r = CRED_RECORDS.find((x) => x.id === params.id);
    if (r) {
      r.status = b.action === "verify" ? "verified" : "rejected";
      if (b.action === "verify") { r.valid_until = "2028-06-16"; r.days_to_expiry = 730; }
    }
    return HttpResponse.json(r ?? {});
  }),
  http.get("/api/hr/credentialing/grants", () => HttpResponse.json(CRED_GRANTS)),
  http.post("/api/hr/credentialing/grants/:id/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    const g = CRED_GRANTS.find((x) => x.id === params.id);
    if (g) {
      g.status = b.action === "grant" ? "granted" : b.action === "deny" ? "denied" : "revoked";
      if (b.action === "grant") { g.granted_on = "2026-06-16"; g.expires_on = "2028-06-16"; }
    }
    return HttpResponse.json(g ?? {});
  }),
  http.get("/api/employee/me/credentialing", () => HttpResponse.json(CRED_RECORDS[0] ?? null)),
  http.get("/api/employee/me/privileges", () =>
    HttpResponse.json(CRED_GRANTS.filter((g) => g.employee_id === "emp2"))
  ),

  // ── Clinical rostering & skill-mix safety (P3.S2) ──
  http.get("/api/hr/rostering/requirements", () => HttpResponse.json(ROSTER_REQUIREMENTS)),
  http.post("/api/hr/rostering/requirements", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, unknown>;
    return HttpResponse.json({
      id: `req${ROSTER_REQUIREMENTS.length + 1}`, department_id: b.department_id ?? "dept-icu",
      department_name_en: "ICU", shift_id: b.shift_id ?? "sh-n", shift_name_en: "Night",
      min_total: b.min_total ?? 1, min_nurses: b.min_nurses ?? 0, min_doctors: b.min_doctors ?? 0,
      required_privilege_id: b.required_privilege_id ?? null, required_privilege_name_en: null,
      notes: b.notes ?? null, is_active: true,
    }, { status: 201 });
  }),
  http.post("/api/hr/rostering/assign", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, string>;
    return HttpResponse.json({
      id: `sa${Date.now()}`, date: b.date, shift_id: b.shift_id, shift_name_en: "Night",
      start_time: "00:00:00", end_time: "08:00:00", employee_id: b.employee_id,
    }, { status: 201 });
  }),
  http.get("/api/hr/rostering/safety", ({ request }) => {
    const url = new URL(request.url);
    return HttpResponse.json({
      department_id: url.searchParams.get("department_id") ?? "dept-icu",
      department_name_en: "ICU", date: url.searchParams.get("date") ?? "2026-06-16",
      safe: false, shifts: ROSTER_SAFETY,
    });
  }),

  // ── On-call duty & CME/CPD (P3.S3) ──
  http.get("/api/hr/oncall", () => HttpResponse.json(ONCALL_ROTA)),
  http.post("/api/hr/oncall", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, string>;
    return HttpResponse.json({
      id: `oc${Date.now()}`, department_id: b.department_id ?? "dept-icu", department_name_en: "ICU",
      employee_id: b.employee_id, employee_name: "Dr. Rajesh Sharma", date: b.date,
      role: b.role ?? "primary", contact_phone: b.contact_phone ?? null, notes: b.notes ?? null,
    }, { status: 201 });
  }),
  http.get("/api/hr/cme", () => HttpResponse.json(CME_SUMMARY.records)),
  http.get("/api/hr/cme/summary/:id", () => HttpResponse.json(CME_SUMMARY)),
  http.get("/api/employee/me/oncall", () => HttpResponse.json(ONCALL_ROTA)),
  http.get("/api/employee/me/cme", () => HttpResponse.json(CME_SUMMARY)),
  // ── NABH HRM evidence pack (A3) ──
  http.get("/api/hr/nabh/summary", () => HttpResponse.json(NABH_SUMMARY)),
  http.get("/api/hr/nabh/evidence/:id", ({ params }) =>
    HttpResponse.json(_nabhEvidence(String(params.id)))
  ),
  // ── Recruitment / ATS (AI resume parsing, HITL) ──
  http.get("/api/hr/recruitment/requisitions", () => HttpResponse.json(REQUISITIONS)),
  http.post("/api/hr/recruitment/requisitions", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, unknown>;
    const r = {
      id: `req${REQUISITIONS.length + 1}`, hospital_id: b.hospital_id ?? "hosp-kanpur",
      department_id: b.department_id ?? null, designation_id: null, title: b.title ?? "New role",
      description: b.description ?? null, employment_type: b.employment_type ?? null,
      openings: b.openings ?? 1, status: "open", candidate_count: 0,
    };
    REQUISITIONS.unshift(r);
    return HttpResponse.json(r, { status: 201 });
  }),
  http.get("/api/hr/recruitment/requisitions/:id", ({ params }) =>
    HttpResponse.json(REQUISITIONS.find((r) => r.id === params.id) ?? {})
  ),
  http.get("/api/hr/recruitment/candidates", ({ request }) => {
    const reqId = new URL(request.url).searchParams.get("requisition_id");
    return HttpResponse.json(reqId ? CANDIDATES.filter((c) => c.requisition_id === reqId) : CANDIDATES);
  }),
  http.post("/api/hr/recruitment/candidates", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, unknown>;
    const c = {
      id: `cand${CANDIDATES.length + 1}`, requisition_id: b.requisition_id, full_name: b.full_name ?? "New candidate",
      email: b.email ?? null, phone: b.phone ?? null, source: b.source ?? null, resume_text: b.resume_text ?? null,
      status: "applied", ai_draft: null, ai_draft_status: "none", parsed_data: null, parsed_at: null, reviewed_at: null,
    };
    CANDIDATES.unshift(c);
    return HttpResponse.json(c, { status: 201 });
  }),
  http.get("/api/hr/recruitment/candidates/:id", ({ params }) =>
    HttpResponse.json(CANDIDATES.find((c) => c.id === params.id) ?? {})
  ),
  http.post("/api/hr/recruitment/candidates/:id/parse", ({ params }) => {
    const c = CANDIDATES.find((x) => x.id === params.id);
    if (c) { c.ai_draft = _demoParse(String(c.resume_text ?? "")); c.ai_draft_status = "pending"; c.parsed_at = new Date().toISOString(); }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/recruitment/candidates/:id/parse/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    const c = CANDIDATES.find((x) => x.id === params.id);
    if (c) {
      if (b.action === "accept") {
        const d = (c.ai_draft ?? {}) as Record<string, unknown>;
        c.parsed_data = d; c.ai_draft_status = "accepted";
        if (!c.email && d.email) c.email = d.email;
        if (!c.phone && d.phone) c.phone = d.phone;
      } else {
        c.ai_draft = null; c.ai_draft_status = "rejected";
      }
      c.reviewed_at = new Date().toISOString();
    }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/recruitment/candidates/:id/status", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { status?: string };
    const c = CANDIDATES.find((x) => x.id === params.id);
    if (c && b.status) c.status = b.status;
    return HttpResponse.json(c ?? {});
  }),
  // ── HR Copilot (advisory, read-only AI) ──
  http.get("/api/hr/copilot/context", () => HttpResponse.json(COPILOT_CONTEXT)),
  http.post("/api/hr/copilot/ask", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as { question?: string };
    return HttpResponse.json({ answer: _copilotAnswer(b.question ?? ""), context: COPILOT_CONTEXT });
  }),
  // ── Performance / PMS (Phase 2 — appraisals, HITL AI summary) ──
  http.get("/api/hr/performance/cycles", () => HttpResponse.json(PMS_CYCLES)),
  http.post("/api/hr/performance/cycles", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, unknown>;
    const cy = { id: `cy${PMS_CYCLES.length + 1}`, name: b.name ?? "New cycle", period_label: b.period_label ?? null, status: "active", starts_on: null, ends_on: null, appraisal_count: 0 };
    PMS_CYCLES.unshift(cy);
    return HttpResponse.json(cy, { status: 201 });
  }),
  http.get("/api/hr/performance/appraisals", ({ request }) => {
    const cid = new URL(request.url).searchParams.get("cycle_id");
    return HttpResponse.json(cid ? PMS_APPRAISALS.filter((a) => a.cycle_id === cid) : PMS_APPRAISALS);
  }),
  http.post("/api/hr/performance/appraisals", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const ap = {
      id: `ap${PMS_APPRAISALS.length + 1}`, cycle_id: b.cycle_id, employee_id: b.employee_id,
      employee_name: "New Employee", manager_id: null, status: "self_review",
      self_rating: null, self_comments: null, self_submitted_at: null,
      manager_rating: null, manager_comments: null, overall_rating: null, finalized_at: null,
      ai_summary_draft: null, ai_summary_status: "none",
      goals: (b.goals ?? []).map((g: any, i: number) => ({ id: `ng${i}`, title: g.title, description: null, weight: g.weight ?? 1, self_rating: null, manager_rating: null, comments: null })),
    };
    PMS_APPRAISALS.unshift(ap);
    return HttpResponse.json(ap, { status: 201 });
  }),
  http.get("/api/hr/performance/appraisals/:id", ({ params }) => HttpResponse.json(_findAppraisal(String(params.id)) ?? {})),
  http.post("/api/hr/performance/appraisals/:id/summary", ({ params }) => {
    const a = _findAppraisal(String(params.id));
    if (a) { a.ai_summary_draft = `${a.employee_name} has delivered solid performance across ${a.goals.length} goal(s) this cycle. Self-assessment is constructive; confirm against observed outcomes and agree development areas for next cycle.`; a.ai_summary_status = "pending"; }
    return HttpResponse.json(a ?? {});
  }),
  http.post("/api/hr/performance/appraisals/:id/summary/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    const a = _findAppraisal(String(params.id));
    if (a) {
      if (b.action === "accept") { a.manager_comments = a.ai_summary_draft; a.ai_summary_status = "accepted"; }
      else { a.ai_summary_draft = null; a.ai_summary_status = "rejected"; }
    }
    return HttpResponse.json(a ?? {});
  }),
  http.post("/api/hr/performance/appraisals/:id/manager-review", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const a = _findAppraisal(String(params.id));
    if (a) {
      (b.goals ?? []).forEach((gr: any) => { const g = a.goals.find((x: any) => x.id === gr.goal_id); if (g) g.manager_rating = gr.rating; });
      const rated = a.goals.filter((g: any) => g.manager_rating != null);
      const totalW = rated.reduce((s: number, g: any) => s + g.weight, 0) || 1;
      a.overall_rating = rated.length ? Math.round((rated.reduce((s: number, g: any) => s + g.manager_rating * g.weight, 0) / totalW) * 100) / 100 : b.manager_rating ?? null;
      a.manager_rating = b.manager_rating ?? null;
      if (b.manager_comments != null) a.manager_comments = b.manager_comments;
      a.status = "completed"; a.finalized_at = new Date().toISOString();
    }
    return HttpResponse.json(a ?? {});
  }),
  http.get("/api/employee/me/appraisals", () => HttpResponse.json(PMS_APPRAISALS)),
  http.post("/api/employee/me/appraisals/:id/self-review", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const a = _findAppraisal(String(params.id));
    if (a) {
      (b.goals ?? []).forEach((gr: any) => { const g = a.goals.find((x: any) => x.id === gr.goal_id); if (g) g.self_rating = gr.rating; });
      a.self_rating = b.self_rating ?? null; a.self_comments = b.self_comments ?? null;
      a.self_submitted_at = new Date().toISOString(); a.status = "manager_review";
    }
    return HttpResponse.json(a ?? {});
  }),
  // ── Training / L&D (Phase 2 — catalogue, sessions, roster) ──
  http.get("/api/hr/training/courses", () => HttpResponse.json(LND_COURSES)),
  http.post("/api/hr/training/courses", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const co = { id: `co${LND_COURSES.length + 1}`, title: b.title ?? "New course", category: b.category ?? "clinical", description: b.description ?? null, is_mandatory: !!b.is_mandatory, validity_days: b.validity_days ?? null, is_active: true };
    LND_COURSES.unshift(co);
    return HttpResponse.json(co, { status: 201 });
  }),
  http.get("/api/hr/training/sessions", () => HttpResponse.json(LND_SESSIONS)),
  http.post("/api/hr/training/sessions", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const co = LND_COURSES.find((x) => x.id === b.course_id);
    const se = { id: `se${LND_SESSIONS.length + 1}`, course_id: b.course_id, course_title: co?.title ?? null, scheduled_on: b.scheduled_on ?? null, faculty: b.faculty ?? null, venue: b.venue ?? null, capacity: b.capacity ?? null, status: "scheduled" };
    LND_SESSIONS.unshift(se);
    return HttpResponse.json(se, { status: 201 });
  }),
  http.post("/api/hr/training/nominate", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const se = LND_SESSIONS.find((x) => x.id === b.session_id);
    const co = LND_COURSES.find((x) => x.id === se?.course_id);
    const out = (b.employee_ids ?? []).map((eid: string) => {
      const ex = LND_RECORDS.find((r) => r.session_id === b.session_id && r.employee_id === eid);
      if (ex) return ex;
      const rec = { id: `re${LND_RECORDS.length + 1}`, employee_id: eid, employee_name: "New Employee", course_id: se?.course_id, session_id: b.session_id, course_title: co?.title ?? "", is_mandatory: !!co?.is_mandatory, status: "nominated", completed_on: null, expires_on: null, expired: false, score: null };
      LND_RECORDS.unshift(rec);
      return rec;
    });
    return HttpResponse.json(out, { status: 201 });
  }),
  http.get("/api/hr/training/records", ({ request }) => {
    const sid = new URL(request.url).searchParams.get("session_id");
    return HttpResponse.json(sid ? LND_RECORDS.filter((r) => r.session_id === sid) : LND_RECORDS);
  }),
  http.post("/api/hr/training/records/:id/complete", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const r = _findRecord(String(params.id));
    if (r) {
      const co = LND_COURSES.find((x) => x.id === r.course_id);
      const today = new Date();
      r.status = "completed";
      r.completed_on = (b.completed_on ?? today.toISOString().slice(0, 10));
      r.expires_on = co?.validity_days ? new Date(today.getTime() + co.validity_days * 864e5).toISOString().slice(0, 10) : null;
      r.score = b.score ?? null; r.expired = false;
    }
    return HttpResponse.json(r ?? {});
  }),
  http.get("/api/employee/me/training", () => HttpResponse.json(LND_RECORDS)),
  // ── Onboarding (Phase 2 — cases + checklist) ──
  http.get("/api/hr/onboarding/cases", ({ request }) => {
    const st = new URL(request.url).searchParams.get("status");
    return HttpResponse.json(st ? ONB_CASES.filter((c) => c.status === st) : ONB_CASES);
  }),
  http.post("/api/hr/onboarding/cases", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const id = `onb${ONB_CASES.length + 1}`;
    const tasks = b.seed_checklist === false ? [] : _onbTasks(id);
    const kase = {
      id, full_name: b.full_name ?? "New Hire", email: b.email ?? null, phone: b.phone ?? null,
      designation_title: b.designation_title ?? null, department_id: null, hospital_id: b.hospital_id ?? "h1",
      join_date: b.join_date ?? null, employment_type: b.employment_type ?? "full_time",
      status: "invited", employee_id: null, notes: null, tasks, progress: _onbProgress(tasks),
    };
    ONB_CASES.unshift(kase);
    return HttpResponse.json(kase, { status: 201 });
  }),
  http.get("/api/hr/onboarding/cases/:id", ({ params }) => HttpResponse.json(_findCase(String(params.id)) ?? {})),
  http.patch("/api/hr/onboarding/cases/:id/status", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { status?: string };
    const c = _findCase(String(params.id));
    if (c && b.status && b.status !== "completed") c.status = b.status;
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/onboarding/cases/:id/complete", ({ params }) => {
    const c = _findCase(String(params.id));
    if (c && c.progress.ready_to_complete) { c.status = "completed"; c.employee_id = `emp-${c.id}`; }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/onboarding/tasks/:id/submit", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { document_name?: string };
    const found = _findTask(String(params.id));
    if (found) {
      found.task.status = "submitted"; found.task.document_name = b.document_name ?? null; found.task.review_note = null;
      if (found.kase.status === "invited") found.kase.status = "in_progress";
      _refreshProgress(found.kase);
    }
    return HttpResponse.json(found?.task ?? {});
  }),
  http.post("/api/hr/onboarding/tasks/:id/verify", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string; note?: string };
    const found = _findTask(String(params.id));
    if (found && found.task.status === "submitted") {
      found.task.status = b.action === "verify" ? "verified" : "rejected";
      found.task.review_note = b.note ?? null;
      _refreshProgress(found.kase);
    }
    return HttpResponse.json(found?.task ?? {});
  }),
  // ── Reimbursements (Phase 2 — expense claims; money is paise) ──
  http.get("/api/employee/me/reimbursements", () => HttpResponse.json(REIM_CLAIMS)),
  http.post("/api/employee/me/reimbursements", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const items = (b.items ?? []).map((it: any, i: number) => ({
      id: `ri-${Date.now()}-${i}`, expense_date: it.expense_date ?? null, description: it.description,
      amount_paise: it.amount_paise ?? 0, receipt_name: it.receipt_name ?? null,
    }));
    const total = items.reduce((s: number, it: any) => s + it.amount_paise, 0);
    const claim = {
      id: `rc${REIM_CLAIMS.length + 1}`, employee_id: "emp2", employee_name: "Anita Verma", hospital_id: "h1",
      category: b.category ?? "other", title: b.title ?? "Claim", description: b.description ?? null,
      total_paise: total, approved_paise: null, status: "draft",
      submitted_at: null, review_note: null, paid_at: null, payment_ref: null, items,
    };
    REIM_CLAIMS.unshift(claim);
    return HttpResponse.json(claim, { status: 201 });
  }),
  http.post("/api/employee/me/reimbursements/:id/submit", ({ params }) => {
    const c = _findClaim(String(params.id));
    if (c && c.status === "draft" && c.total_paise > 0) { c.status = "submitted"; c.submitted_at = new Date().toISOString(); }
    return HttpResponse.json(c ?? {});
  }),
  http.get("/api/hr/reimbursements", ({ request }) => {
    const st = new URL(request.url).searchParams.get("status");
    return HttpResponse.json(st ? REIM_CLAIMS.filter((c) => c.status === st) : REIM_CLAIMS);
  }),
  http.get("/api/hr/reimbursements/:id", ({ params }) => HttpResponse.json(_findClaim(String(params.id)) ?? {})),
  http.post("/api/hr/reimbursements/:id/approve", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { approved_paise?: number; note?: string };
    const c = _findClaim(String(params.id));
    if (c && c.status === "submitted") {
      c.status = "approved";
      c.approved_paise = b.approved_paise ?? c.total_paise;
      c.review_note = b.note ?? null;
    }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/reimbursements/:id/reject", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { note?: string };
    const c = _findClaim(String(params.id));
    if (c && c.status === "submitted") { c.status = "rejected"; c.review_note = b.note ?? null; }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/reimbursements/:id/pay", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { payment_ref?: string };
    const c = _findClaim(String(params.id));
    if (c && c.status === "approved") { c.status = "paid"; c.paid_at = new Date().toISOString(); c.payment_ref = b.payment_ref ?? null; }
    return HttpResponse.json(c ?? {});
  }),
  // ── Loans (Phase 2 — salary advances; money is paise) ──
  http.get("/api/employee/me/loans", () => HttpResponse.json(LOANS)),
  http.post("/api/employee/me/loans", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const loan = {
      id: `ln${LOANS.length + 1}`, employee_id: "emp2", employee_name: "Anita Verma", hospital_id: "h1",
      loan_type: b.loan_type ?? "salary_advance", principal_paise: b.principal_paise ?? 0,
      interest_rate: 0, tenure_months: b.tenure_months ?? 1, emi_paise: 0, total_payable_paise: 0,
      outstanding_paise: 0, reason: b.reason ?? null, status: "requested", review_note: null,
      disbursed_at: null, repayments: [],
    };
    LOANS.unshift(loan);
    return HttpResponse.json(loan, { status: 201 });
  }),
  http.post("/api/employee/me/loans/:id/cancel", ({ params }) => {
    const l = _findLoan(String(params.id));
    if (l && l.status === "requested") l.status = "cancelled";
    return HttpResponse.json(l ?? {});
  }),
  http.get("/api/hr/loans", ({ request }) => {
    const st = new URL(request.url).searchParams.get("status");
    return HttpResponse.json(st ? LOANS.filter((l) => l.status === st) : LOANS);
  }),
  http.get("/api/hr/loans/:id", ({ params }) => HttpResponse.json(_findLoan(String(params.id)) ?? {})),
  http.post("/api/hr/loans/:id/approve", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const l = _findLoan(String(params.id));
    if (l && l.status === "requested") {
      if (b.interest_rate != null) l.interest_rate = b.interest_rate;
      if (b.tenure_months != null) l.tenure_months = b.tenure_months;
      const interest = Math.round(l.principal_paise * (l.interest_rate / 100) * (l.tenure_months / 12));
      l.total_payable_paise = l.principal_paise + interest;
      l.emi_paise = Math.floor(l.total_payable_paise / l.tenure_months);
      l.status = "approved"; l.review_note = b.note ?? null;
    }
    return HttpResponse.json(l ?? {});
  }),
  http.post("/api/hr/loans/:id/reject", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { note?: string };
    const l = _findLoan(String(params.id));
    if (l && l.status === "requested") { l.status = "rejected"; l.review_note = b.note ?? null; }
    return HttpResponse.json(l ?? {});
  }),
  http.post("/api/hr/loans/:id/disburse", ({ params }) => {
    const l = _findLoan(String(params.id));
    if (l && l.status === "approved") {
      const lastEmi = l.total_payable_paise - l.emi_paise * (l.tenure_months - 1);
      l.repayments = Array.from({ length: l.tenure_months }, (_, i) => ({
        id: `${l.id}-r${i + 1}`, installment_no: i + 1, due_date: null,
        amount_paise: i + 1 === l.tenure_months ? lastEmi : l.emi_paise,
        status: "scheduled", paid_on: null,
      }));
      l.outstanding_paise = l.total_payable_paise; l.status = "active";
      l.disbursed_at = new Date().toISOString();
    }
    return HttpResponse.json(l ?? {});
  }),
  http.post("/api/hr/loans/repayments/:rid/pay", ({ params }) => {
    const found = _findRepayment(String(params.rid));
    if (found && found.rep.status === "scheduled") {
      found.rep.status = "paid"; found.rep.paid_on = new Date().toISOString().slice(0, 10);
      found.loan.outstanding_paise = Math.max(0, found.loan.outstanding_paise - found.rep.amount_paise);
      if (found.loan.repayments.every((r: any) => r.status === "paid")) found.loan.status = "closed";
    }
    return HttpResponse.json(found?.loan ?? {});
  }),
  // ── Exit + auto-FnF (Phase 2 capstone — money is paise) ──
  http.get("/api/hr/exits", ({ request }) => {
    const st = new URL(request.url).searchParams.get("status");
    return HttpResponse.json(st ? EXIT_CASES.filter((c) => c.status === st) : EXIT_CASES);
  }),
  http.post("/api/hr/exits", async ({ request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, any>;
    const id = `ex${EXIT_CASES.length + 1}`;
    const items = b.seed_clearance === false ? [] : _exitClearance(id);
    const kase = {
      id, employee_id: b.employee_id, employee_name: "New Exit", hospital_id: "h1",
      exit_type: b.exit_type ?? "resignation", reason: b.reason ?? null,
      notice_date: b.notice_date ?? null, last_working_day: b.last_working_day ?? null,
      status: items.length ? "clearance" : "initiated", settlement_status: "pending",
      final_salary_paise: 0, leave_encashment_paise: 0, gratuity_paise: 0, bonus_paise: 0,
      reimbursement_payable_paise: 0, loan_recovery_paise: 0, notice_recovery_paise: 0, other_deduction_paise: 0,
      gross_settlement_paise: 0, net_settlement_paise: 0, settlement_note: null, settled_at: null,
      clearance_complete: false, clearance_items: items,
    };
    EXIT_CASES.unshift(kase);
    return HttpResponse.json(kase, { status: 201 });
  }),
  http.get("/api/hr/exits/:id", ({ params }) => HttpResponse.json(_findExit(String(params.id)) ?? {})),
  http.post("/api/hr/exits/clearance/:itemId", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { status?: string; note?: string };
    const found = _findClearance(String(params.itemId));
    if (found) {
      found.item.status = b.status ?? "cleared"; found.item.note = b.note ?? null;
      found.kase.clearance_complete = _exitComplete(found.kase.clearance_items);
    }
    return HttpResponse.json(found?.kase ?? {});
  }),
  http.post("/api/hr/exits/:id/settlement", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as Record<string, number>;
    const c = _findExit(String(params.id));
    if (c && _exitComplete(c.clearance_items)) {
      // Auto-pull: outstanding active loans + approved-unpaid reimbursements for the employee.
      c.loan_recovery_paise = LOANS.filter((l) => l.employee_id === c.employee_id && l.status === "active")
        .reduce((s, l) => s + l.outstanding_paise, 0);
      c.reimbursement_payable_paise = REIM_CLAIMS.filter((r) => r.employee_id === c.employee_id && r.status === "approved")
        .reduce((s, r) => s + (r.approved_paise ?? 0), 0);
      c.final_salary_paise = b.final_salary_paise ?? 0;
      c.leave_encashment_paise = b.leave_encashment_paise ?? 0;
      c.gratuity_paise = b.gratuity_paise ?? 0;
      c.bonus_paise = b.bonus_paise ?? 0;
      c.notice_recovery_paise = b.notice_recovery_paise ?? 0;
      c.other_deduction_paise = b.other_deduction_paise ?? 0;
      c.gross_settlement_paise = c.final_salary_paise + c.leave_encashment_paise + c.gratuity_paise + c.bonus_paise + c.reimbursement_payable_paise;
      c.net_settlement_paise = c.gross_settlement_paise - (c.loan_recovery_paise + c.notice_recovery_paise + c.other_deduction_paise);
      c.settlement_status = "computed"; c.status = "settlement";
    }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/exits/:id/settlement/approve", ({ params }) => {
    const c = _findExit(String(params.id));
    if (c && c.settlement_status === "computed") c.settlement_status = "approved";
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/exits/:id/complete", ({ params }) => {
    const c = _findExit(String(params.id));
    if (c && c.settlement_status === "approved") { c.settlement_status = "paid"; c.status = "completed"; c.settled_at = new Date().toISOString(); }
    return HttpResponse.json(c ?? {});
  }),
  http.post("/api/hr/exits/:id/cancel", ({ params }) => {
    const c = _findExit(String(params.id));
    if (c && c.status !== "completed") c.status = "cancelled";
    return HttpResponse.json(c ?? {});
  }),
  // ── Attrition prediction (Phase 2 — AI + HITL) ──
  http.post("/api/hr/attrition/scan", () => {
    const flagged = ATTR_RISKS.filter((r) => r.band !== "low");
    flagged.forEach((r) => { r.last_scan_at = new Date().toISOString(); });
    const by_band = { high: flagged.filter((r) => r.band === "high").length, medium: flagged.filter((r) => r.band === "medium").length };
    return HttpResponse.json({
      scanned: 12, flagged: flagged.length, by_band,
      briefing: `${flagged.length} staff are flagged for attrition risk (${by_band.high} high, ${by_band.medium} medium). Most common drivers: low appraisal ratings, financial stress. Prioritise 1:1 retention conversations with the high-band staff first.`,
      risks: flagged,
    });
  }),
  http.get("/api/hr/attrition/risks", ({ request }) => {
    const st = new URL(request.url).searchParams.get("status");
    const band = new URL(request.url).searchParams.get("band");
    let rows = ATTR_RISKS;
    if (st) rows = rows.filter((r) => r.status === st);
    if (band) rows = rows.filter((r) => r.band === band);
    return HttpResponse.json(rows);
  }),
  http.post("/api/hr/attrition/risks/:id/action", ({ params }) => {
    const r = _findRisk(String(params.id));
    if (r) { r.recommended_action = _attritionAction(r); r.ai_action_status = "pending"; }
    return HttpResponse.json(r ?? {});
  }),
  http.post("/api/hr/attrition/risks/:id/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { decision?: string; note?: string };
    const r = _findRisk(String(params.id));
    if (r) {
      if (b.decision === "acknowledge") {
        r.status = "acknowledged";
        if (r.ai_action_status === "pending") r.ai_action_status = "accepted";
      } else {
        r.status = "dismissed";
        if (r.ai_action_status === "pending") { r.ai_action_status = "rejected"; r.recommended_action = null; }
      }
      r.review_note = b.note ?? null;
    }
    return HttpResponse.json(r ?? {});
  }),
  // ── ESS notifications (P3.S5) ──
  http.get("/api/employee/me/notifications", () =>
    HttpResponse.json({
      notifications: ESS_NOTIFICATIONS,
      unread_count: ESS_NOTIFICATIONS.filter((x) => !x.read_at).length,
      total: ESS_NOTIFICATIONS.length,
    })
  ),
  http.post("/api/employee/me/notifications/:id/read", ({ params }) => {
    const x = ESS_NOTIFICATIONS.find((nn) => nn.id === params.id);
    if (x) x.read_at = new Date().toISOString();
    return HttpResponse.json({ ok: true });
  }),
  http.post("/api/employee/me/notifications/read-all", () => {
    let updated = 0;
    ESS_NOTIFICATIONS.forEach((nn) => { if (!nn.read_at) { nn.read_at = new Date().toISOString(); updated++; } });
    return HttpResponse.json({ updated });
  }),

  // ── Locum / contract (P3.S4) ──
  http.get("/api/hr/locum/engagements", () => HttpResponse.json(LOCUM_ENGAGEMENTS)),
  http.get("/api/hr/locum/engagements/:id", ({ params }) => {
    const e = LOCUM_ENGAGEMENTS.find((x) => x.id === params.id) ?? LOCUM_ENGAGEMENTS[0];
    return HttpResponse.json({ ...e, sessions: LOCUM_SESSIONS.filter((s) => s.engagement_id === params.id) });
  }),
  http.post("/api/hr/locum/engagements/:id/decision", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { action?: string };
    const e = LOCUM_ENGAGEMENTS.find((x) => x.id === params.id);
    if (e) {
      // Mirror the credential gate: cannot activate an un-credentialed locum.
      if (b.action === "activate" && !e.credentialed) {
        return HttpResponse.json({ detail: "Locum has no current verified credentialing record" }, { status: 400 });
      }
      e.status = b.action === "activate" ? "active" : b.action === "complete" ? "completed" : "cancelled";
    }
    return HttpResponse.json(e ?? {});
  }),
  http.post("/api/hr/locum/engagements/:id/sessions", async ({ params, request }) => {
    const b = (await request.json().catch(() => ({}))) as { date?: string; units?: number };
    const s = {
      id: `ls${LOCUM_SESSIONS.length + 1}`, engagement_id: params.id as string,
      date: b.date ?? "2026-06-16", units: b.units ?? 1, amount_paise: Math.round((b.units ?? 1) * 800000),
      notes: null, is_paid: false,
    };
    LOCUM_SESSIONS.push(s);
    return HttpResponse.json(s, { status: 201 });
  }),
  http.post("/api/hr/locum/sessions/:id/pay", ({ params }) => {
    const s = LOCUM_SESSIONS.find((x) => x.id === params.id);
    if (s) s.is_paid = true;
    return HttpResponse.json(s ?? {});
  }),
  http.get("/api/employee/me/locum", () => HttpResponse.json(LOCUM_ENGAGEMENTS.slice(0, 1))),
];

// ── Handlers ──────────────────────────────────────────────────────────────────
export const handlers = [
  // Auth
  http.post("/api/auth/otp/send", () =>
    HttpResponse.json({ message: "OTP sent successfully" })
  ),
  http.post("/api/auth/otp/verify", () =>
    HttpResponse.json({
      // JWT with sub=p1, role=patient, patient_id=p1 (base64-encoded mock)
      access_token: "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJwMSIsInJvbGUiOiJwYXRpZW50IiwicGF0aWVudF9pZCI6InAxIn0.mock",
      token_type: "bearer",
    })
  ),

  // Staff auth (admin / doctor)
  http.post("/api/auth/staff/login", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as {
      username?: string;
      password?: string;
    };
    const username = (body.username ?? "").trim().toLowerCase();
    const password = body.password ?? "";

    // Demo credentials
    const STAFF_USERS: Record<
      string,
      {
        password: string;
        role: "admin" | "doctor" | "pharmacist" | "nurse" | "employee" | "hr_manager" | "payroll_admin";
        displayName: string;
      }
    > = {
      admin:      { password: "admin123",  role: "admin",      displayName: "Hospital Administrator" },
      ops:        { password: "ops123",    role: "admin",      displayName: "Operations Lead" },
      doctor:     { password: "doctor123", role: "doctor",     displayName: "Dr. Priya Sharma" },
      drsharma:   { password: "doctor123", role: "doctor",     displayName: "Dr. Priya Sharma" },
      pharmacist: { password: "pharma123", role: "pharmacist", displayName: "Pharmacy Lead" },
      pharma:     { password: "pharma123", role: "pharmacist", displayName: "Pharmacy Lead" },
      nurse:      { password: "nurse123",  role: "nurse",      displayName: "Head Nurse Anjali" },
      // Employee / HR & Workforce ERP portal (HR programme S0).
      employee:   { password: "employee123", role: "employee",      displayName: "Anita Verma" },
      hr:         { password: "hr123",       role: "hr_manager",    displayName: "HR Manager" },
      payroll:    { password: "payroll123",  role: "payroll_admin", displayName: "Payroll Admin" },
    };

    const user = STAFF_USERS[username];
    if (!user || user.password !== password) {
      return HttpResponse.json(
        { detail: "Invalid username or password" },
        { status: 401 }
      );
    }
    return HttpResponse.json({
      access_token: `eyJhbGciOiJIUzI1NiJ9.${btoa(
        JSON.stringify({ sub: username, role: user.role })
      )}.mock`,
      token_type: "bearer",
      role: user.role,
      username,
      display_name: user.displayName,
    });
  }),

  // ── Employee / HR & Workforce ERP (HR programme S1) ──────────────────────────
  ...HR_HANDLERS,

  // Hospitals
  http.get("/api/hospitals", () => HttpResponse.json(HOSPITALS)),
  http.get("/api/hospitals/:id", ({ params }) => {
    const h = HOSPITALS.find((x) => x.id === params.id) ?? HOSPITALS[0];
    return HttpResponse.json({ ...h, specialties: ["Cardiology", "Orthopedics", "Pediatrics"], bed_count: 200, icu_count: 24, emergency_phone: h.phone, lat: null, lng: null });
  }),

  // Specialties
  http.get("/api/specialties", () => HttpResponse.json(SPECIALTIES)),

  // Doctors
  http.get("/api/doctors", ({ request }) => {
    const url = new URL(request.url);
    const search = url.searchParams.get("search")?.toLowerCase() ?? "";
    const specialty = url.searchParams.get("specialty") ?? "";
    const city = url.searchParams.get("city") ?? "";
    let result = DOCTORS;
    if (search) result = result.filter((d) => d.name.toLowerCase().includes(search) || d.specialty.toLowerCase().includes(search));
    if (specialty) result = result.filter((d) => d.specialty === specialty);
    if (city) result = result.filter((d) => d.city === city);
    return HttpResponse.json(result);
  }),
  http.get("/api/doctors/:id", ({ params }) => {
    const d = DOCTORS.find((x) => x.id === params.id) ?? DOCTORS[0];
    return HttpResponse.json(d);
  }),
  http.get("/api/doctors/:id/slots", () =>
    HttpResponse.json([{ date: new Date().toISOString().split("T")[0], slots: SLOTS }])
  ),

  // Appointments
  http.post("/api/appointments", () =>
    HttpResponse.json({ id: "new-appt", ...DASHBOARD.upcoming_appointments[0], status: "confirmed" })
  ),
  http.get("/api/appointments/mine", () =>
    HttpResponse.json(DASHBOARD.upcoming_appointments)
  ),
  http.patch("/api/appointments/:id/cancel", ({ params }) =>
    HttpResponse.json({ ...DASHBOARD.upcoming_appointments[0], id: params.id as string, status: "cancelled" })
  ),

  // Portal
  http.get("/api/patients/me/dashboard", () => HttpResponse.json(DASHBOARD)),
  http.get("/api/patients/me/vitals", () =>
    HttpResponse.json([DASHBOARD.latest_vitals])
  ),
  http.get("/api/patients/me/records", () =>
    HttpResponse.json([
      { id: "r1", record_type: "lab_report", title: "CBC Report", file_url: null, recorded_at: new Date(Date.now() - 7 * 86400000).toISOString() },
      { id: "r2", record_type: "imaging", title: "Chest X-Ray", file_url: null, recorded_at: new Date(Date.now() - 14 * 86400000).toISOString() },
    ])
  ),
  http.get("/api/patients/me/medications", () =>
    HttpResponse.json(DASHBOARD.active_medications.map((m) => ({ ...m, start_date: new Date(Date.now() - 30 * 86400000).toISOString(), end_date: null })))
  ),

  // Operations
  http.get("/api/operations/metrics", ({ request }) => {
    const url = new URL(request.url);
    const facilityId = url.searchParams.get("facility_id") ?? "h1";
    const base = OPERATIONS_BY_FACILITY[facilityId] ?? OPERATIONS_BY_FACILITY.h1;

    // Inject ±1 jitter on counts so the dashboard feels live across refreshes.
    const jitter = (n: number, max = 1) =>
      Math.max(0, Math.round(n + (Math.random() * 2 - 1) * max));

    return HttpResponse.json({
      ...base,
      metrics: base.metrics.map((m: any) => {
        if (m.key === "opd_queue") return { ...m, value_current: jitter(m.value_current, 3) };
        if (m.key === "icu_availability") return { ...m, value_current: jitter(m.value_current, 1) };
        return m;
      }),
      department_loads: base.department_loads.map((d: any) => ({
        ...d,
        load_percent: Math.min(100, Math.max(0, jitter(d.load_percent, 2))),
      })),
    });
  }),

  // Grievance
  http.post("/api/grievance", () =>
    HttpResponse.json({ id: "g1", message: "Grievance submitted successfully" })
  ),
  http.get("/api/grievance", () =>
    HttpResponse.json([
      { id: "g1", name: "Ramesh Kumar", email: "ramesh@example.com", subject: "Long waiting time at OPD", description: "I had to wait for over 2 hours at the OPD despite having a confirmed appointment. The staff were unresponsive to queries.", status: "open", created_at: new Date(Date.now() - 2 * 86400000).toISOString(), updated_at: new Date(Date.now() - 2 * 86400000).toISOString() },
      { id: "g2", name: "Sunita Devi", email: "sunita@example.com", subject: "Billing discrepancy", description: "The bill I received does not match the treatment I received. There are extra charges listed.", status: "in_progress", created_at: new Date(Date.now() - 5 * 86400000).toISOString(), updated_at: new Date(Date.now() - 1 * 86400000).toISOString() },
    ])
  ),
  http.patch("/api/grievance/:id/status", ({ params }) =>
    HttpResponse.json({ id: params.id, status: "resolved" })
  ),

  // Aria SSE — streaming mock
  http.post("/api/aria/chat", () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        const tokens = ["Based on your symptoms, ", "I recommend consulting a ", "specialist. ", "Please monitor your condition closely."];
        for (const t of tokens) {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "token", content: t })}\n\n`));
          await new Promise((r) => setTimeout(r, 100));
        }
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "triage", severity: "routine", specialty: "General Medicine", confidence: 0.82, suggested_doctors: [DOCTORS[2]] })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { "Content-Type": "text/event-stream" } });
  }),

  // Search
  http.get("/api/search", () => HttpResponse.json([])),

  // ── Pharmacy ──────────────────────────────────────────────────────────────
  http.get("/api/pharmacy/summary", () =>
    HttpResponse.json({
      sku_count: 482,
      pending_refills: 17,
      dispensed_today: 89,
      low_stock: 6,
      expiring_30d: 9,
      inventory: [
        { id: "rx1", name: "Metformin 500mg",      category: "Antidiabetic",      stock: 1240, expires: "2026-09-12", status: "ok" },
        { id: "rx2", name: "Atorvastatin 10mg",    category: "Statin",            stock: 860,  expires: "2026-07-30", status: "ok" },
        { id: "rx3", name: "Amoxicillin 500mg",    category: "Antibiotic",        stock: 64,   expires: "2026-06-04", status: "low" },
        { id: "rx4", name: "Salbutamol Inhaler",   category: "Bronchodilator",    stock: 22,   expires: "2026-08-22", status: "low" },
        { id: "rx5", name: "Insulin Glargine",     category: "Antidiabetic",      stock: 9,    expires: "2026-05-28", status: "critical" },
        { id: "rx6", name: "Paracetamol 650mg",    category: "Analgesic",         stock: 3200, expires: "2027-01-15", status: "ok" },
        { id: "rx7", name: "Amlodipine 5mg",       category: "Antihypertensive",  stock: 540,  expires: "2026-06-18", status: "expiring" },
        { id: "rx8", name: "Ondansetron 4mg",      category: "Antiemetic",        stock: 110,  expires: "2026-10-02", status: "ok" },
        { id: "rx9", name: "Cefixime 200mg",       category: "Antibiotic",        stock: 38,   expires: "2026-06-25", status: "low" },
      ],
      refill_queue: [
        { id: "rq1", patient: "Ramesh Kumar",      medication: "Metformin 500mg",   requested_at: new Date(Date.now() - 1800000).toISOString() },
        { id: "rq2", patient: "Sunita Devi",       medication: "Atorvastatin 10mg", requested_at: new Date(Date.now() - 3600000).toISOString() },
        { id: "rq3", patient: "Arjun Singh",       medication: "Amlodipine 5mg",    requested_at: new Date(Date.now() - 5400000).toISOString() },
        { id: "rq4", patient: "Priya Sharma",      medication: "Insulin Glargine",  requested_at: new Date(Date.now() - 7200000).toISOString() },
        { id: "rq5", patient: "Vikram Yadav",      medication: "Salbutamol Inhaler",requested_at: new Date(Date.now() - 9000000).toISOString() },
      ],
    })
  ),
  http.post("/api/pharmacy/refills/:id/fulfill", ({ params }) =>
    HttpResponse.json({ id: params.id as string, status: "dispensed" })
  ),

  // ── Nurse portal ──────────────────────────────────────────────────────────
  http.get("/api/nurse/dashboard", () => {
    const now = Date.now();
    return HttpResponse.json({
      patients_assigned: 8,
      vitals_overdue: 2,
      tasks_pending: 5,
      discharges_ready: 1,
      ward_patients: [
        { id: "adm1", patient_id: "p10", patient_name: "Ramesh Kumar", age: 62, gender: "M", bed: "W2-B04", ward: "General Ward 2", admitted_at: new Date(now - 3 * 86400000).toISOString(), diagnosis: "Pneumonia", doctor_name: "Dr. Priya Sharma", last_vitals: { bp: "130/85", hr: 88, spo2: 94, temp: 100.2, recorded_at: new Date(now - 7200000).toISOString() }, vitals_overdue: false },
        { id: "adm2", patient_id: "p11", patient_name: "Sunita Devi", age: 45, gender: "F", bed: "W2-B07", ward: "General Ward 2", admitted_at: new Date(now - 1 * 86400000).toISOString(), diagnosis: "Post-op cholecystectomy", doctor_name: "Dr. Amit Verma", last_vitals: { bp: "118/76", hr: 72, spo2: 98, temp: 98.6, recorded_at: new Date(now - 3600000).toISOString() }, vitals_overdue: false },
        { id: "adm3", patient_id: "p12", patient_name: "Arjun Singh", age: 28, gender: "M", bed: "W1-B02", ward: "General Ward 1", admitted_at: new Date(now - 5 * 86400000).toISOString(), diagnosis: "Dengue fever", doctor_name: "Dr. Sunita Gupta", last_vitals: { bp: "110/70", hr: 96, spo2: 97, temp: 101.4, recorded_at: new Date(now - 14400000).toISOString() }, vitals_overdue: true },
        { id: "adm4", patient_id: "p13", patient_name: "Priya Yadav", age: 34, gender: "F", bed: "W1-B05", ward: "General Ward 1", admitted_at: new Date(now - 2 * 86400000).toISOString(), diagnosis: "Acute gastroenteritis", doctor_name: "Dr. Priya Sharma", last_vitals: null, vitals_overdue: true },
        { id: "adm5", patient_id: "p14", patient_name: "Vikram Tiwari", age: 71, gender: "M", bed: "ICU-B03", ward: "ICU", admitted_at: new Date(now - 4 * 86400000).toISOString(), diagnosis: "Acute MI — post-stent", doctor_name: "Dr. Priya Sharma", last_vitals: { bp: "142/92", hr: 68, spo2: 96, temp: 98.2, recorded_at: new Date(now - 1800000).toISOString() }, vitals_overdue: false },
        { id: "adm6", patient_id: "p15", patient_name: "Meera Joshi", age: 56, gender: "F", bed: "W2-B01", ward: "General Ward 2", admitted_at: new Date(now - 6 * 86400000).toISOString(), diagnosis: "Diabetic foot ulcer", doctor_name: "Dr. Amit Verma", last_vitals: { bp: "126/80", hr: 76, spo2: 99, temp: 98.8, recorded_at: new Date(now - 5400000).toISOString() }, vitals_overdue: false },
        { id: "adm7", patient_id: "p16", patient_name: "Rajesh Pandey", age: 48, gender: "M", bed: "W1-B08", ward: "General Ward 1", admitted_at: new Date(now - 1 * 86400000).toISOString(), diagnosis: "Cellulitis — IV antibiotics", doctor_name: "Dr. Sunita Gupta", last_vitals: { bp: "134/88", hr: 82, spo2: 97, temp: 99.8, recorded_at: new Date(now - 2700000).toISOString() }, vitals_overdue: false },
        { id: "adm8", patient_id: "p17", patient_name: "Kavita Mishra", age: 39, gender: "F", bed: "W2-B09", ward: "General Ward 2", admitted_at: new Date(now - 7 * 86400000).toISOString(), diagnosis: "COPD exacerbation — discharge ready", doctor_name: "Dr. Priya Sharma", last_vitals: { bp: "120/78", hr: 74, spo2: 97, temp: 98.4, recorded_at: new Date(now - 900000).toISOString() }, vitals_overdue: false },
      ],
      tasks: [
        { id: "nt1", patient_name: "Ramesh Kumar", bed: "W2-B04", ward: "General Ward 2", description: "Administer IV antibiotics — Ceftriaxone 1g", priority: "high", status: "pending", due_at: new Date(now + 1800000).toISOString(), completed_at: null },
        { id: "nt2", patient_name: "Arjun Singh", bed: "W1-B02", ward: "General Ward 1", description: "Record vitals — 4-hourly monitoring", priority: "high", status: "pending", due_at: new Date(now - 600000).toISOString(), completed_at: null },
        { id: "nt3", patient_name: "Vikram Tiwari", bed: "ICU-B03", ward: "ICU", description: "Post-stent vitals check and ECG lead inspection", priority: "high", status: "in_progress", due_at: new Date(now + 900000).toISOString(), completed_at: null },
        { id: "nt4", patient_name: "Meera Joshi", bed: "W2-B01", ward: "General Ward 2", description: "Wound dressing change — diabetic foot", priority: "medium", status: "pending", due_at: new Date(now + 3600000).toISOString(), completed_at: null },
        { id: "nt5", patient_name: "Sunita Devi", bed: "W2-B07", ward: "General Ward 2", description: "Post-op ambulation assist", priority: "medium", status: "pending", due_at: new Date(now + 5400000).toISOString(), completed_at: null },
        { id: "nt6", patient_name: "Priya Yadav", bed: "W1-B05", ward: "General Ward 1", description: "Start oral rehydration — assess intake output", priority: "medium", status: "pending", due_at: new Date(now + 7200000).toISOString(), completed_at: null },
        { id: "nt7", patient_name: "Kavita Mishra", bed: "W2-B09", ward: "General Ward 2", description: "Discharge vitals and paperwork", priority: "low", status: "pending", due_at: new Date(now + 10800000).toISOString(), completed_at: null },
        { id: "nt8", patient_name: "Rajesh Pandey", bed: "W1-B08", ward: "General Ward 1", description: "Blood draw for CBC follow-up", priority: "medium", status: "completed", due_at: new Date(now - 3600000).toISOString(), completed_at: new Date(now - 3000000).toISOString() },
      ],
    });
  }),
  http.post("/api/nurse/admissions/:id/vitals", () =>
    HttpResponse.json({ message: "Vitals recorded" })
  ),
  http.post("/api/nurse/tasks", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(
      {
        id: `nt-${Date.now()}`,
        admission_id: (body.admission_id as string) ?? "adm1",
        patient_name: "Ward Patient",
        bed: "W2-B04",
        ward: "General Ward 2",
        description: (body.description as string) ?? "",
        task_type: (body.task_type as string) ?? "other",
        priority: (body.priority as string) ?? "medium",
        status: "pending",
        due_at: (body.due_at as string) ?? new Date(Date.now() + 3600000).toISOString(),
        completed_at: null,
      },
      { status: 201 }
    );
  }),
  http.patch("/api/nurse/tasks/:id", async ({ params, request }) => {
    const body = (await request.json()) as { status?: string };
    return HttpResponse.json({ id: params.id as string, status: body.status ?? "completed" });
  }),
  http.get("/api/nurse/handovers", () => HttpResponse.json([])),
  http.post("/api/nurse/handovers/ai-draft", async ({ request }) => {
    const body = (await request.json()) as { shift?: string };
    const shift = body.shift ?? "morning";
    return HttpResponse.json({
      situation: `${shift[0].toUpperCase()}${shift.slice(1)} shift handover — 8 patients on the ward, 2 awaiting vitals, 5 open nursing tasks (2 high-priority).`,
      background:
        "• W2-B04 — Ramesh Kumar: Pneumonia\n• ICU-B03 — Vikram Tiwari: Acute MI — post-stent\n• W1-B02 — Arjun Singh: Dengue fever",
      assessment:
        "Most patients stable; 2 awaiting a fresh set of vitals. Post-stent patient in ICU needs continued cardiac monitoring.",
      recommendation:
        "Clear high-priority medication rounds first, complete due vitals for the two overdue patients, and escalate any deterioration to the attending doctor.",
    });
  }),
  http.post("/api/nurse/handovers/:id/:action", ({ params }) =>
    HttpResponse.json({
      id: params.id as string,
      status: params.action === "submit" ? "submitted" : "acknowledged",
    })
  ),
  http.post("/api/nurse/handovers", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(
      {
        id: `ho-${Date.now()}`,
        shift: (body.shift as string) ?? "morning",
        ward_id: (body.ward_id as string) ?? null,
        situation: (body.situation as string) ?? null,
        background: (body.background as string) ?? null,
        assessment: (body.assessment as string) ?? null,
        recommendation: (body.recommendation as string) ?? null,
        status: body.submit ? "submitted" : "draft",
        ai_assisted: Boolean(body.ai_assisted),
        submitted_at: body.submit ? new Date().toISOString() : null,
        acknowledged_at: null,
        created_at: new Date().toISOString(),
      },
      { status: 201 }
    );
  }),
  http.get("/api/nurse/mar", () => {
    const now = Date.now();
    const mk = (
      id: string, name: string, bed: string, drug: string, dose: string, mins: number
    ) => ({
      id, admission_id: `adm-${id}`, patient_id: `p-${id}`, patient_name: name,
      bed, ward: "General Ward 2", drug_name: drug, dose, route: "oral",
      scheduled_at: new Date(now + mins * 60000).toISOString(),
      status: "due", overdue: mins < 0, administered_at: null, reason: null, notes: null,
    });
    return HttpResponse.json([
      mk("m1", "Ramesh Kumar", "W2-B04", "Ceftriaxone 1g", "1 g", -20),
      mk("m2", "Sunita Devi", "W2-B07", "Pantoprazole 40mg", "40 mg", 15),
      mk("m3", "Vikram Tiwari", "ICU-B03", "Aspirin 75mg", "75 mg", 90),
      mk("m4", "Ramesh Kumar", "W2-B04", "Paracetamol 650mg", "650 mg", 120),
    ]);
  }),
  http.post("/api/nurse/mar/:id", async ({ params, request }) => {
    const body = (await request.json()) as { action?: string; reason?: string };
    return HttpResponse.json({
      id: params.id as string,
      status: body.action ?? "given",
      administered_at: new Date().toISOString(),
      reason: body.reason ?? null,
    });
  }),
  http.get("/api/nurse/admissions/:id/care-plan", ({ params }) => {
    const aid = params.id as string;
    return HttpResponse.json([
      { id: "cp1", admission_id: aid, category: "goal", description: "Maintain SpO₂ above 94%", status: "open", met_at: null, created_at: new Date().toISOString() },
      { id: "cp2", admission_id: aid, category: "intervention", description: "2-hourly position change", status: "met", met_at: new Date().toISOString(), created_at: new Date().toISOString() },
    ]);
  }),
  http.post("/api/nurse/admissions/:id/care-plan", async ({ params, request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(
      {
        id: `cp-${Date.now()}`, admission_id: params.id as string,
        category: (body.category as string) ?? "intervention",
        description: (body.description as string) ?? "", status: "open",
        met_at: null, created_at: new Date().toISOString(),
      },
      { status: 201 }
    );
  }),
  http.patch("/api/nurse/care-plan/:id", async ({ params, request }) => {
    const body = (await request.json()) as { status?: string };
    return HttpResponse.json({
      id: params.id as string, admission_id: "adm1", category: "intervention",
      description: "", status: body.status ?? "met",
      met_at: body.status === "met" ? new Date().toISOString() : null,
      created_at: new Date().toISOString(),
    });
  }),
  http.get("/api/nurse/admissions/:id/io", ({ params }) =>
    HttpResponse.json({
      admission_id: params.id as string, date: new Date().toISOString().slice(0, 10),
      intake_ml: 700, output_ml: 350, balance_ml: 350,
      events: [
        { id: "io1", admission_id: params.id as string, kind: "intake", event_type: "iv", volume_ml: 500, recorded_at: new Date(Date.now() - 5 * 3600000).toISOString(), notes: null },
        { id: "io2", admission_id: params.id as string, kind: "intake", event_type: "oral", volume_ml: 200, recorded_at: new Date(Date.now() - 2 * 3600000).toISOString(), notes: null },
        { id: "io3", admission_id: params.id as string, kind: "output", event_type: "urine", volume_ml: 350, recorded_at: new Date(Date.now() - 3 * 3600000).toISOString(), notes: null },
      ],
    })
  ),
  http.post("/api/nurse/admissions/:id/io", async ({ params, request }) => {
    const body = (await request.json()) as { kind?: string; volume_ml?: number };
    const v = body.volume_ml ?? 0;
    const intake = 700 + (body.kind === "intake" ? v : 0);
    const output = 350 + (body.kind === "output" ? v : 0);
    return HttpResponse.json(
      { admission_id: params.id as string, date: new Date().toISOString().slice(0, 10), intake_ml: intake, output_ml: output, balance_ml: intake - output, events: [] },
      { status: 201 }
    );
  }),
  http.get("/api/nurse/escalations", () => {
    const now = Date.now();
    return HttpResponse.json([
      { id: "esc1", admission_id: "adm5", patient_id: "p14", patient_name: "Vikram Tiwari", bed: "ICU-B03", ward: "ICU", severity: "high", reason: "Rising heart rate and dropping SpO₂ — please review.", vitals_summary: "BP 142/92, HR 110, SpO₂ 93% (NEWS2≈5)", status: "open", acknowledged_at: null, created_at: new Date(now - 1800000).toISOString() },
    ]);
  }),
  http.post("/api/nurse/admissions/:id/escalate", async ({ params, request }) => {
    const body = (await request.json()) as { reason?: string; severity?: string };
    return HttpResponse.json(
      {
        id: `esc-${Date.now()}`, admission_id: params.id as string, patient_id: "p1",
        patient_name: "Ward Patient", bed: "W2-B04", ward: "General Ward 2",
        severity: body.severity ?? "high", reason: body.reason ?? "",
        vitals_summary: "BP 130/85, HR 110, SpO₂ 93% (NEWS2≈5)", status: "open",
        acknowledged_at: null, created_at: new Date().toISOString(),
      },
      { status: 201 }
    );
  }),
  http.post("/api/nurse/escalations/:id/acknowledge", ({ params }) =>
    HttpResponse.json({
      id: params.id as string, admission_id: "adm5", patient_id: "p14",
      patient_name: "Vikram Tiwari", bed: "ICU-B03", ward: "ICU", severity: "high",
      reason: "", vitals_summary: null, status: "acknowledged",
      acknowledged_at: new Date().toISOString(), created_at: new Date().toISOString(),
    })
  ),

  // ── Doctor's portal ───────────────────────────────────────────────────────
  ...doctorHandlers,
  ...ariaHandlers,
  ...inventoryHandlers,
  ...feedbackHandlers,
];
