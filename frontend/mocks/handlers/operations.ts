/**
 * MSW handlers for the Operations Command Centre (`/api/operations/*`).
 *
 * Serves the combined dashboard payload plus the alert-lifecycle mutations
 * so the whole portal works offline (`npm run dev:mock`). Response shapes
 * must match `OpsDashboardData` / `OpsAlertDetail` from `lib/api.ts`.
 *
 * Demo story — one cohesive "busy but well-run day" across the network:
 * - Kanpur (h1)    runs hot: ICU critical, OPD surge predicted, one alert
 *   already acknowledged and being worked — shows active management.
 * - Lucknow (h2)   healthy: ahead of surgery schedule, one pharmacy warning.
 * - Gorakhpur (h3) quiet: light load, lab TAT drifting above target.
 *
 * Numbers are internally consistent on purpose (ward beds sum to facility
 * totals, funnel stages decrease monotonically, OT cases match the surgery
 * KPI, ED waiting matches the Emergency department load row) so the story
 * survives leadership scrutiny. A small jitter keeps counts "breathing"
 * between the 30-second refetches.
 *
 * Alert lifecycle state is held in module memory: PATCH mutations update
 * `ALERTS` in place and the next dashboard fetch reflects them.
 */

import { http, HttpResponse } from "msw";

import type {
  OpsAlertDetail,
  OpsDashboardData,
  OpsSeriesPoint,
} from "@/lib/api";

// ── Helpers ───────────────────────────────────────────────────────────────────

const minutesAgo = (m: number) => new Date(Date.now() - m * 60_000).toISOString();

/** Two-hourly census points, 00:00 → 22:00 (labels match the x-axis chips). */
const censusSeries = (values: number[]): OpsSeriesPoint[] =>
  values.map((value, i) => ({ label: `${String(i * 2).padStart(2, "0")}:00`, value }));

/** Seven daily occupancy-% points ending today (2026-07-16 is a Thursday). */
const weekSeries = (values: number[]): OpsSeriesPoint[] => {
  const days = ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Thu"];
  return values.map((value, i) => ({ label: days[i], value }));
};

const jitterInt = (n: number, max = 1) =>
  Math.max(0, Math.round(n + (Math.random() * 2 - 1) * max));

// ── Alert lifecycle store (module memory — resets on reload) ─────────────────

const ALERTS: Record<string, OpsAlertDetail[]> = {
  h1: [
    {
      id: "al1",
      title: "ICU Capacity Warning",
      message:
        "Predicted 2 new ICU admissions in the next 4 hours against 3 free beds. Step-down protocol recommended.",
      severity: "critical",
      created_at: minutesAgo(38),
      status: "acknowledged",
      department: "Critical Care",
      action_required: "Free at least 2 ICU beds before the 6 PM admission window.",
      recommendation:
        "Move 2 stable ICU patients to HDU beds 12–13 and fast-track the pending cardiology discharge in bed ICU-07.",
      recommendation_decision: null,
      assigned_to: "Dr. Meera Nair · ICU Lead",
      acknowledged_at: minutesAgo(24),
      resolved_at: null,
    },
    {
      id: "al2",
      title: "OPD Surge Predicted 2–4 PM",
      message:
        "AI forecasts 35% above-average OPD volume this afternoon, concentrated in Cardiology and Medicine.",
      severity: "warn",
      created_at: minutesAgo(52),
      status: "new",
      department: "OPD",
      action_required: "Confirm afternoon staffing before 1:30 PM.",
      recommendation:
        "Deploy 1 additional resident physician to OPD rooms 4–6 between 2 and 4 PM.",
      recommendation_decision: null,
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
    {
      id: "al3",
      title: "Blood Bank — Optimal Stock",
      message:
        "All blood groups adequately stocked; O-negative holds a 14-day buffer. No procurement action needed.",
      severity: "ok",
      created_at: minutesAgo(95),
      status: "new",
      department: "Blood Bank",
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
    {
      id: "al0",
      title: "Oxygen Line Pressure Fluctuation — Ward B",
      message:
        "Manifold pressure dipped 8% at 06:40. Maintenance replaced the regulator valve; readings stable for 90 minutes.",
      severity: "warn",
      created_at: minutesAgo(320),
      status: "resolved",
      department: "Engineering",
      assigned_to: "R. Verma · Biomedical",
      acknowledged_at: minutesAgo(310),
      resolved_at: minutesAgo(128),
    },
  ],
  h2: [
    {
      id: "al4",
      title: "Pharmacy Restock Due",
      message:
        "Cardiac medications below the 7-day buffer. Reorder should be placed by end of day.",
      severity: "warn",
      created_at: minutesAgo(20),
      status: "new",
      department: "Pharmacy",
      action_required: "Place purchase order for 4 cardiac SKUs today.",
      recommendation:
        "Raise a purchase order for the 4 flagged cardiac SKUs with the primary vendor (2-day lead time).",
      recommendation_decision: null,
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
    {
      id: "al5",
      title: "OPD Throughput — Strong",
      message:
        "Wait times 22% below target; patient satisfaction trending up week-over-week.",
      severity: "ok",
      created_at: minutesAgo(40),
      status: "new",
      department: "OPD",
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
    {
      id: "al6",
      title: "Maintenance Window Tonight",
      message:
        "Cath-lab 2 scheduled offline 11 PM–2 AM for calibration. Non-urgent cases reroute to Cath-lab 1.",
      severity: "ok",
      created_at: minutesAgo(75),
      status: "acknowledged",
      department: "Cardiology",
      assigned_to: "S. Kulkarni · Ops Manager",
      acknowledged_at: minutesAgo(60),
      resolved_at: null,
    },
  ],
  h3: [
    {
      id: "al7",
      title: "Lab TAT Above Target",
      message:
        "Routine biochemistry turnaround at 58 min against the 45-min target — one analyser down for calibration.",
      severity: "warn",
      created_at: minutesAgo(30),
      status: "new",
      department: "Laboratory",
      action_required: "Restore second analyser or reroute overflow to Kanpur hub lab.",
      recommendation:
        "Reroute non-urgent samples to the Kanpur hub lab for the next 3 hours while calibration completes.",
      recommendation_decision: null,
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
    {
      id: "al8",
      title: "All Departments Within Targets",
      message: "No department exceeding 70% load. Operations at healthy steady-state.",
      severity: "ok",
      created_at: minutesAgo(50),
      status: "new",
      department: "Operations",
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
    {
      id: "al9",
      title: "Telemedicine Slots Underutilised",
      message:
        "60% of teleconsult slots unfilled this week. Opening slots to neighbouring districts recommended.",
      severity: "warn",
      created_at: minutesAgo(90),
      status: "new",
      department: "Telemedicine",
      recommendation:
        "Open next week's teleconsult slots to Deoria and Kushinagar district health centres.",
      recommendation_decision: null,
      assigned_to: null,
      acknowledged_at: null,
      resolved_at: null,
    },
  ],
};

// ── Per-facility dashboard payloads ──────────────────────────────────────────

const DASHBOARDS: Record<string, Omit<OpsDashboardData, "alerts">> = {
  // Kanpur — flagship, running hot. 240 beds / 186 occupied (78%).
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
        status_label: "AI: surge expected 2–4 PM",
      },
      {
        key: "icu_availability",
        value_current: 3, value_total: 24, unit: "beds",
        trend: "down", alert_level: "critical",
        sub_label: "of 24 ICU beds free",
        status_label: "⚠ Step-down protocol advised",
      },
      {
        key: "surgeries_today",
        value_current: 11, value_total: null, unit: "cases",
        trend: "stable", alert_level: "ok",
        sub_label: "8 done · 3 in progress",
        status_label: "On schedule",
        breakdown: { done: 8, pending: 3 },
      },
    ],
    department_loads: [
      { department_name: "Cardiology",       load_percent: 89, current_patients: 17, average_wait_minutes: 28 },
      { department_name: "Emergency & ICU",  load_percent: 87, current_patients: 23, average_wait_minutes: 8 },
      { department_name: "Neurology",        load_percent: 74, current_patients: 11, average_wait_minutes: 22 },
      { department_name: "Gastroenterology", load_percent: 70, current_patients: 14, average_wait_minutes: 18 },
      { department_name: "Orthopedics",      load_percent: 62, current_patients: 12, average_wait_minutes: 15 },
      { department_name: "Gynecology & Obs", load_percent: 55, current_patients: 9,  average_wait_minutes: 12 },
    ],
    census_24h: censusSeries([171, 168, 166, 165, 168, 172, 178, 181, 183, 185, 184, 186]),
    occupancy_7d: weekSeries([71, 69, 68, 73, 75, 76, 78]),
    flow: [
      { key: "arrivals",   count: 412 },
      { key: "triaged",    count: 397 },
      { key: "in_consult", count: 236 },
      { key: "admitted",   count: 38 },
      { key: "discharged", count: 31 },
    ],
    ed: {
      waiting: 23, avg_wait_minutes: 8, boarding: 4, ambulances_enroute: 2,
      triage_critical: 3, triage_urgent: 9, triage_standard: 11,
    },
    wards: [
      { ward: "ICU",        total_beds: 24, occupied: 21, cleaning: 1, blocked: 0 },
      { ward: "General A",  total_beds: 60, occupied: 49, cleaning: 3, blocked: 1 },
      { ward: "General B",  total_beds: 60, occupied: 47, cleaning: 2, blocked: 1 },
      { ward: "Private",    total_beds: 40, occupied: 29, cleaning: 2, blocked: 0 },
      { ward: "Maternity",  total_beds: 28, occupied: 22, cleaning: 1, blocked: 0 },
      { ward: "Pediatrics", total_beds: 28, occupied: 18, cleaning: 0, blocked: 0 },
    ],
    forecast: {
      expected_discharges: 21, expected_admissions: 26,
      net_free_beds_evening: 49, confidence_pct: 84,
    },
    ot: {
      utilisation_pct: 82, cases_done: 8, cases_total: 11, avg_turnover_minutes: 24,
      theatres: [
        { theatre: "OT-1", status: "in_use",      current_case: "CABG",                    utilisation_pct: 96 },
        { theatre: "OT-2", status: "in_use",      current_case: "Total Knee Replacement",  utilisation_pct: 88 },
        { theatre: "OT-3", status: "turnover",    current_case: null,                      utilisation_pct: 79 },
        { theatre: "OT-4", status: "in_use",      current_case: "Lap. Cholecystectomy",    utilisation_pct: 84 },
        { theatre: "OT-5", status: "idle",        current_case: null,                      utilisation_pct: 71 },
        { theatre: "OT-6", status: "maintenance", current_case: null,                      utilisation_pct: 0 },
      ],
    },
    service_lines: {
      lab_tat_minutes: 52, lab_tat_target: 45, lab_pending: 34,
      pharmacy_pending: 17, pharmacy_low_stock: 6,
      blood_units_total: 142, blood_groups_low: [],
      staff_on_duty: 312, staff_rostered: 324, nurse_patient_ratio: "1:5",
    },
    finance: {
      revenue_today: 4_820_000, collections_pct: 91,
      pending_claims: 37, claims_value: 8_610_000,
    },
  },

  // Lucknow — healthy day, ahead of surgical schedule. 220 beds / 143 (65%).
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
        status_label: "AI: flow normal",
      },
      {
        key: "icu_availability",
        value_current: 7, value_total: 18, unit: "beds",
        trend: "up", alert_level: "ok",
        sub_label: "of 18 ICU beds free",
        status_label: "Healthy availability",
      },
      {
        key: "surgeries_today",
        value_current: 14, value_total: null, unit: "cases",
        trend: "up", alert_level: "ok",
        sub_label: "10 done · 4 in progress",
        status_label: "Ahead of schedule",
        breakdown: { done: 10, pending: 4 },
      },
    ],
    department_loads: [
      { department_name: "Orthopedics",      load_percent: 80, current_patients: 16, average_wait_minutes: 24 },
      { department_name: "Gynecology & Obs", load_percent: 78, current_patients: 13, average_wait_minutes: 16 },
      { department_name: "Cardiology",       load_percent: 72, current_patients: 14, average_wait_minutes: 18 },
      { department_name: "Emergency & ICU",  load_percent: 68, current_patients: 18, average_wait_minutes: 10 },
      { department_name: "Neurology",        load_percent: 55, current_patients: 8,  average_wait_minutes: 14 },
      { department_name: "Gastroenterology", load_percent: 45, current_patients: 7,  average_wait_minutes: 11 },
    ],
    census_24h: censusSeries([149, 147, 146, 144, 143, 145, 148, 150, 147, 145, 144, 143]),
    occupancy_7d: weekSeries([69, 70, 67, 68, 67, 66, 65]),
    flow: [
      { key: "arrivals",   count: 301 },
      { key: "triaged",    count: 293 },
      { key: "in_consult", count: 187 },
      { key: "admitted",   count: 24 },
      { key: "discharged", count: 29 },
    ],
    ed: {
      waiting: 18, avg_wait_minutes: 10, boarding: 1, ambulances_enroute: 1,
      triage_critical: 1, triage_urgent: 7, triage_standard: 10,
    },
    wards: [
      { ward: "ICU",        total_beds: 18, occupied: 11, cleaning: 1, blocked: 0 },
      { ward: "General A",  total_beds: 56, occupied: 38, cleaning: 2, blocked: 0 },
      { ward: "General B",  total_beds: 56, occupied: 36, cleaning: 2, blocked: 1 },
      { ward: "Private",    total_beds: 40, occupied: 26, cleaning: 1, blocked: 0 },
      { ward: "Maternity",  total_beds: 26, occupied: 18, cleaning: 1, blocked: 0 },
      { ward: "Pediatrics", total_beds: 24, occupied: 14, cleaning: 0, blocked: 0 },
    ],
    forecast: {
      expected_discharges: 18, expected_admissions: 14,
      net_free_beds_evening: 81, confidence_pct: 89,
    },
    ot: {
      utilisation_pct: 74, cases_done: 10, cases_total: 14, avg_turnover_minutes: 21,
      theatres: [
        { theatre: "OT-1", status: "in_use",   current_case: "PTCA + Stent",        utilisation_pct: 90 },
        { theatre: "OT-2", status: "in_use",   current_case: "Hysterectomy",        utilisation_pct: 82 },
        { theatre: "OT-3", status: "in_use",   current_case: "Spinal Decompression", utilisation_pct: 78 },
        { theatre: "OT-4", status: "in_use",   current_case: "Hernia Repair",       utilisation_pct: 75 },
        { theatre: "OT-5", status: "turnover", current_case: null,                  utilisation_pct: 46 },
      ],
    },
    service_lines: {
      lab_tat_minutes: 41, lab_tat_target: 45, lab_pending: 21,
      pharmacy_pending: 9, pharmacy_low_stock: 4,
      blood_units_total: 118, blood_groups_low: ["B−"],
      staff_on_duty: 268, staff_rostered: 276, nurse_patient_ratio: "1:4",
    },
    finance: {
      revenue_today: 3_640_000, collections_pct: 94,
      pending_claims: 22, claims_value: 5_120_000,
    },
  },

  // Gorakhpur — quiet steady-state, lab drifting. 180 beds / 94 (52%).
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
        status_label: "AI: light load",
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
        sub_label: "5 done · 1 in progress",
        status_label: "On schedule",
        breakdown: { done: 5, pending: 1 },
      },
    ],
    department_loads: [
      { department_name: "Emergency & ICU",  load_percent: 60, current_patients: 11, average_wait_minutes: 7 },
      { department_name: "Gastroenterology", load_percent: 55, current_patients: 8,  average_wait_minutes: 12 },
      { department_name: "Orthopedics",      load_percent: 50, current_patients: 7,  average_wait_minutes: 13 },
      { department_name: "Cardiology",       load_percent: 45, current_patients: 6,  average_wait_minutes: 11 },
      { department_name: "Gynecology & Obs", load_percent: 42, current_patients: 5,  average_wait_minutes: 10 },
      { department_name: "Neurology",        load_percent: 38, current_patients: 4,  average_wait_minutes: 9 },
    ],
    census_24h: censusSeries([97, 96, 95, 95, 94, 93, 95, 96, 95, 94, 94, 94]),
    occupancy_7d: weekSeries([55, 54, 52, 53, 54, 53, 52]),
    flow: [
      { key: "arrivals",   count: 198 },
      { key: "triaged",    count: 192 },
      { key: "in_consult", count: 121 },
      { key: "admitted",   count: 12 },
      { key: "discharged", count: 15 },
    ],
    ed: {
      waiting: 11, avg_wait_minutes: 7, boarding: 0, ambulances_enroute: 0,
      triage_critical: 0, triage_urgent: 4, triage_standard: 7,
    },
    wards: [
      { ward: "ICU",        total_beds: 16, occupied: 7,  cleaning: 0, blocked: 0 },
      { ward: "General A",  total_beds: 48, occupied: 26, cleaning: 1, blocked: 0 },
      { ward: "General B",  total_beds: 48, occupied: 24, cleaning: 1, blocked: 2 },
      { ward: "Private",    total_beds: 32, occupied: 17, cleaning: 1, blocked: 0 },
      { ward: "Maternity",  total_beds: 20, occupied: 12, cleaning: 0, blocked: 0 },
      { ward: "Pediatrics", total_beds: 16, occupied: 8,  cleaning: 0, blocked: 0 },
    ],
    forecast: {
      expected_discharges: 9, expected_admissions: 8,
      net_free_beds_evening: 87, confidence_pct: 91,
    },
    ot: {
      utilisation_pct: 58, cases_done: 5, cases_total: 6, avg_turnover_minutes: 19,
      theatres: [
        { theatre: "OT-1", status: "in_use",   current_case: "Appendectomy", utilisation_pct: 72 },
        { theatre: "OT-2", status: "idle",     current_case: null,           utilisation_pct: 55 },
        { theatre: "OT-3", status: "turnover", current_case: null,           utilisation_pct: 47 },
      ],
    },
    service_lines: {
      lab_tat_minutes: 58, lab_tat_target: 45, lab_pending: 18,
      pharmacy_pending: 5, pharmacy_low_stock: 1,
      blood_units_total: 86, blood_groups_low: ["AB−", "O−"],
      staff_on_duty: 189, staff_rostered: 198, nurse_patient_ratio: "1:4",
    },
    finance: {
      revenue_today: 1_960_000, collections_pct: 88,
      pending_claims: 14, claims_value: 2_340_000,
    },
  },
};

/** Cross-facility band — derived once from the payloads so it can't drift. */
function networkBand() {
  const meta: Record<string, { name: string; city: string }> = {
    h1: { name: "Regency Hospital Kanpur",    city: "Kanpur" },
    h2: { name: "Regency Hospital Lucknow",   city: "Lucknow" },
    h3: { name: "Regency Hospital Gorakhpur", city: "Gorakhpur" },
  };
  return Object.entries(DASHBOARDS).map(([id, d]) => {
    const beds = d.metrics.find((m) => m.key === "bed_occupancy");
    const icu = d.metrics.find((m) => m.key === "icu_availability");
    const opd = d.metrics.find((m) => m.key === "opd_queue");
    const critical = (ALERTS[id] ?? []).filter(
      (a) => a.severity === "critical" && a.status !== "resolved"
    ).length;
    const worst = d.metrics.some((m) => m.alert_level === "critical") || critical > 0
      ? "critical" as const
      : d.metrics.some((m) => m.alert_level === "warn")
      ? "warn" as const
      : "ok" as const;
    return {
      facility_id: id,
      name: meta[id].name,
      city: meta[id].city,
      occupancy_pct: beds?.value_total
        ? Math.round((beds.value_current / beds.value_total) * 100)
        : 0,
      icu_free: icu?.value_current ?? 0,
      opd_waiting: opd?.value_current ?? 0,
      critical_alerts: critical,
      status: worst,
    };
  });
}

function findAlert(id: string): OpsAlertDetail | undefined {
  return Object.values(ALERTS).flat().find((a) => a.id === id);
}

// ── Handlers ──────────────────────────────────────────────────────────────────

export const operationsHandlers = [
  http.get("/api/operations/dashboard", ({ request }) => {
    const url = new URL(request.url);
    const facilityId = url.searchParams.get("facility_id") ?? "h1";
    const base = DASHBOARDS[facilityId] ?? DASHBOARDS.h1;

    // ±small jitter on live counts so the board "breathes" across refreshes.
    const body: OpsDashboardData = {
      ...base,
      metrics: base.metrics.map((m) => {
        if (m.key === "opd_queue") return { ...m, value_current: jitterInt(m.value_current, 3) };
        if (m.key === "icu_availability") return { ...m, value_current: jitterInt(m.value_current, 1) };
        return m;
      }),
      department_loads: base.department_loads.map((d) => ({
        ...d,
        load_percent: Math.min(100, jitterInt(d.load_percent, 2)),
      })),
      ed: base.ed && { ...base.ed, waiting: jitterInt(base.ed.waiting, 2) },
      alerts: ALERTS[base.facility_id] ?? [],
      network: networkBand(),
    };
    return HttpResponse.json(body);
  }),

  // Lifecycle: new → acknowledged → resolved (assign keeps current status).
  http.patch("/api/operations/alerts/:id", async ({ params, request }) => {
    const alert = findAlert(params.id as string);
    if (!alert) return new HttpResponse(null, { status: 404 });
    const { action, assignee } = (await request.json()) as {
      action: "acknowledge" | "assign" | "resolve";
      assignee?: string;
    };
    if (action === "acknowledge" && alert.status === "new") {
      alert.status = "acknowledged";
      alert.acknowledged_at = new Date().toISOString();
    } else if (action === "assign") {
      alert.assigned_to = assignee ?? "Duty Ops Manager";
      if (alert.status === "new") {
        alert.status = "acknowledged";
        alert.acknowledged_at = new Date().toISOString();
      }
    } else if (action === "resolve") {
      alert.status = "resolved";
      alert.resolved_at = new Date().toISOString();
    }
    return HttpResponse.json(alert);
  }),

  // HITL gate: the AI suggestion is inert until a human accepts or dismisses.
  http.post("/api/operations/alerts/:id/recommendation", async ({ params, request }) => {
    const alert = findAlert(params.id as string);
    if (!alert) return new HttpResponse(null, { status: 404 });
    const { decision } = (await request.json()) as { decision: "accepted" | "dismissed" };
    alert.recommendation_decision = decision;
    if (decision === "accepted" && alert.status === "new") {
      alert.status = "acknowledged";
      alert.acknowledged_at = new Date().toISOString();
    }
    return HttpResponse.json(alert);
  }),
];
