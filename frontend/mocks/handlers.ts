/**
 * MSW handler barrel — aggregates every domain handler into a single
 * array consumed by `browser.ts` and `server.ts`.
 *
 * This file defines handlers for the public-facing API domains (auth,
 * hospitals, specialties, doctors, appointments, patient portal,
 * operations, pharmacy, grievance, copilot, Aria, search, staff auth).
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
      { password: string; role: "admin" | "doctor" | "pharmacist" | "nurse"; displayName: string }
    > = {
      admin:      { password: "admin123",  role: "admin",      displayName: "Hospital Administrator" },
      ops:        { password: "ops123",    role: "admin",      displayName: "Operations Lead" },
      doctor:     { password: "doctor123", role: "doctor",     displayName: "Dr. Priya Sharma" },
      drsharma:   { password: "doctor123", role: "doctor",     displayName: "Dr. Priya Sharma" },
      pharmacist: { password: "pharma123", role: "pharmacist", displayName: "Pharmacy Lead" },
      pharma:     { password: "pharma123", role: "pharmacist", displayName: "Pharmacy Lead" },
      nurse:      { password: "nurse123",  role: "nurse",      displayName: "Head Nurse Anjali" },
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

  // Co-pilot SSE — streaming mock
  http.post("/api/copilot/brief", () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        const tokens = ["Patient presents with ", "chief complaint. ", "Clinical assessment suggests ", "further investigation needed."];
        for (const t of tokens) {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "token", content: t })}\n\n`));
          await new Promise((r) => setTimeout(r, 80));
        }
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "differential", condition: "Hypertension", probability: 0.75, reasoning: "Elevated BP readings consistent with this diagnosis", investigations: ["CBC", "LFT", "ECG"] })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "differential", condition: "Anxiety Disorder", probability: 0.45, reasoning: "Symptoms may be stress-related", investigations: ["Thyroid Panel"] })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { "Content-Type": "text/event-stream" } });
  }),

  http.post("/api/copilot/soap", () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        await new Promise((r) => setTimeout(r, 200));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "soap", subjective: "Patient reports chest discomfort and mild breathlessness for 2 days.", objective: "BP: 138/88 mmHg. HR: 82 bpm. SpO2: 97%. Mild tachycardia noted.", assessment: "Possible hypertensive episode with anxiety component. Rule out cardiac cause.", plan: "1. ECG and cardiac enzymes. 2. Start Amlodipine 5mg OD. 3. Follow up in 3 days. 4. Lifestyle modification counseling." })}\n\n`));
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
  http.patch("/api/nurse/tasks/:id", ({ params }) =>
    HttpResponse.json({ id: params.id as string, status: "completed" })
  ),

  // ── Doctor's portal ───────────────────────────────────────────────────────
  ...doctorHandlers,
  ...ariaHandlers,
];
