/**
 * Patient-canvas tab strip + tab body.
 *
 * Six tabs in fixed order: **Summary / Notes / Prescriptions / Vitals /
 * Medications / History**. The Summary tab is a composite home view
 * showing latest vitals, active meds, and the most recent encounter as
 * three side-by-side cards. The other tabs delegate to dedicated
 * components:
 *
 *   - Notes         → `NotesTab` (Phase 2 SOAP authoring)
 *   - Prescriptions → `PrescriptionsTab` (Phase 4 Rx history + builder)
 *   - Vitals        → `VitalsTable` (last-5 trend table)
 *   - Medications   → `MedicationsList` (active meds with "with food" flag)
 *   - History       → `VisitHistory` (vertical timeline of past encounters)
 *
 * The strip uses a pill-style segmented control that scrolls horizontally
 * on narrow viewports so all 6 tabs remain reachable on mobile.
 */

"use client";

import { useState } from "react";
import { ClipboardList, Activity, Pill, History, Layers, FileSignature } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import type { PatientCanvas } from "@/lib/api";
import { VitalsTable } from "./VitalsTable";
import { MedicationsList } from "./MedicationsList";
import { VisitHistory } from "./VisitHistory";
import { NotesTab } from "@/components/doctor/notes/NotesTab";
import { PrescriptionsTab } from "@/components/doctor/prescription/PrescriptionsTab";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDateTime } from "@/lib/utils/format";

type TabKey = "summary" | "notes" | "prescriptions" | "vitals" | "medications" | "history";

const TAB_ORDER: TabKey[] = [
  "summary", "notes", "prescriptions", "vitals", "medications", "history",
];

const ICON_FOR: Record<TabKey, typeof Layers> = {
  summary:       Layers,
  notes:         ClipboardList,
  prescriptions: FileSignature,
  vitals:        Activity,
  medications:   Pill,
  history:       History,
};

interface CanvasTabsProps {
  patient: PatientCanvas;
}

export function CanvasTabs({ patient }: CanvasTabsProps) {
  const { t } = useI18n();
  const [tab, setTab] = useState<TabKey>("summary");

  return (
    <div className="space-y-4">
      {/* Tab strip */}
      <div
        role="tablist"
        aria-label={t.doctor.canvas.tabs.summary}
        className="inline-flex gap-1 rounded-full border bg-muted/40 p-1 shadow-sm overflow-x-auto max-w-full"
      >
        {TAB_ORDER.map((key) => {
          const Icon = ICON_FOR[key];
          const active = tab === key;
          return (
            <button
              key={key}
              role="tab"
              aria-selected={active}
              onClick={() => setTab(key)}
              className={cn(
                "px-3 sm:px-4 py-1.5 text-xs sm:text-sm font-medium rounded-full whitespace-nowrap transition-all inline-flex items-center gap-1.5",
                active
                  ? "bg-background text-emerald-700 shadow-sm border border-emerald-500/20"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden />
              {t.doctor.canvas.tabs[key]}
            </button>
          );
        })}
      </div>

      {/* Tab body */}
      {tab === "summary"       && <SummaryView patient={patient} />}
      {tab === "notes"         && <NotesTab patientId={patient.id} />}
      {tab === "prescriptions" && <PrescriptionsTab patientId={patient.id} patientName={patient.name} />}
      {tab === "vitals"        && <VitalsTable vitals={patient.recent_vitals} />}
      {tab === "medications"   && <MedicationsList medications={patient.active_medications} />}
      {tab === "history"       && <VisitHistory visits={patient.visit_history} />}
    </div>
  );
}

function SummaryView({ patient }: { patient: PatientCanvas }) {
  const { t } = useI18n();
  const latest = patient.recent_vitals[0];
  const lastVisit = [...patient.visit_history]
    .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime())[0];

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">{t.doctor.canvas.summary.latestVitals}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1.5 text-sm">
          {latest ? (
            <>
              <p>
                <span className="text-muted-foreground text-xs">{t.doctor.canvas.vitals.bp}:</span>{" "}
                <span className="font-semibold tabular-nums">{latest.bp_systolic}/{latest.bp_diastolic}</span>
              </p>
              <p>
                <span className="text-muted-foreground text-xs">{t.doctor.canvas.vitals.hr}:</span>{" "}
                <span className="font-semibold tabular-nums">{latest.heart_rate} bpm</span>
              </p>
              <p>
                <span className="text-muted-foreground text-xs">{t.doctor.canvas.vitals.spo2}:</span>{" "}
                <span className="font-semibold tabular-nums">{latest.spo2}%</span>
              </p>
              {latest.blood_sugar !== null && (
                <p>
                  <span className="text-muted-foreground text-xs">{t.doctor.canvas.vitals.sugar}:</span>{" "}
                  <span className="font-semibold tabular-nums">{latest.blood_sugar} mg/dL</span>
                </p>
              )}
              <p className="text-[11px] text-muted-foreground pt-1">
                {formatDateTime(latest.recorded_at)}
              </p>
            </>
          ) : (
            <p className="text-muted-foreground">{t.doctor.canvas.summary.none}</p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">{t.doctor.canvas.summary.activeMeds}</CardTitle>
        </CardHeader>
        <CardContent>
          {patient.active_medications.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              {t.doctor.canvas.medications.empty}
            </p>
          ) : (
            <ul className="space-y-1 text-sm">
              {patient.active_medications.slice(0, 4).map((m) => (
                <li key={m.id}>
                  <span className="font-medium">{m.name}</span>{" "}
                  <span className="text-xs text-muted-foreground">· {m.frequency}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">{t.doctor.canvas.summary.recentEncounter}</CardTitle>
        </CardHeader>
        <CardContent className="text-sm">
          {lastVisit ? (
            <div className="space-y-1">
              <p className="font-medium">{lastVisit.chief_complaint}</p>
              <p className="text-xs text-muted-foreground">Dx: {lastVisit.diagnosis}</p>
              <p className="text-[11px] text-muted-foreground pt-1">
                {formatDateTime(lastVisit.date)} · {lastVisit.encounter_type}
              </p>
            </div>
          ) : (
            <p className="text-muted-foreground">{t.doctor.canvas.summary.none}</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
