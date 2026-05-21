"use client";

import { useEffect } from "react";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";

import { useI18n } from "@/lib/hooks/useI18n";
import { prescriptionsApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatDateTime } from "@/lib/utils/format";

/**
 * Clean print-friendly prescription view. Renders A4-ish layout with the
 * Regency letterhead. Doctor opens this in a new tab → File ▸ Print ▸ Save
 * as PDF for a portable, signable record. Browser print CSS hides the doctor
 * shell (set in DoctorSidebar/Header/Navbar via `print:hidden`).
 */
export default function PrescriptionPrintPage() {
  const { t } = useI18n();
  const params = useParams<{ id: string }>();
  const id = params?.id;

  const { data: rx, isLoading } = useQuery({
    queryKey: ["doctor", "rx", id],
    queryFn: () => prescriptionsApi.get(id!),
    enabled: !!id,
  });

  // Auto-trigger the print dialog after a beat — feels like a "downloaded PDF".
  useEffect(() => {
    if (!rx) return;
    const handle = setTimeout(() => window.print(), 400);
    return () => clearTimeout(handle);
  }, [rx]);

  if (isLoading || !rx) {
    return (
      <div className="max-w-3xl mx-auto p-8 space-y-4">
        <Skeleton className="h-20 rounded" />
        <Skeleton className="h-40 rounded" />
        <Skeleton className="h-40 rounded" />
      </div>
    );
  }

  return (
    <div className="bg-background min-h-screen">
      {/* Print toolbar — hidden when printing */}
      <div className="print:hidden border-b bg-muted/30">
        <div className="max-w-3xl mx-auto px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            Use your browser's print dialog → "Save as PDF" to export.
          </p>
          <Button onClick={() => window.print()} size="sm">
            <Printer className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            Print
          </Button>
        </div>
      </div>

      {/* The actual prescription paper */}
      <div className="max-w-3xl mx-auto px-6 sm:px-10 py-8 sm:py-10 print:py-6 print:px-8">
        {/* Letterhead */}
        <header className="border-b-2 border-primary/30 pb-5 mb-6 flex items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            {/* Print version: animations disabled — gradient still renders
                but no shimmer/shift to keep the printed letterhead static. */}
            <LogoMark size="lg" animate={false} />
            <div>
              <LogoText size="xl" tagline={false} animate={false} />
              <p className="text-[11px] text-muted-foreground mt-1">
                Kanpur · Lucknow · Gorakhpur
              </p>
            </div>
          </div>
          <div className="text-right">
            <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
              {t.doctor.prescription.printHeading}
            </p>
            <p className="text-[11px] text-muted-foreground tabular-nums mt-1">
              {t.doctor.prescription.issuedOn} {formatDate(rx.signed_at ?? rx.created_at)}
            </p>
            <p className="text-[10px] text-muted-foreground font-mono mt-0.5">
              Rx ID: {rx.id}
            </p>
          </div>
        </header>

        {/* Patient + Doctor */}
        <section className="grid sm:grid-cols-2 gap-4 mb-6 pb-5 border-b">
          <div>
            <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
              {t.doctor.prescription.patientLabel}
            </p>
            <p className="text-base font-semibold">{rx.patient_name}</p>
            <p className="text-xs text-muted-foreground">
              {rx.patient_age}y · {rx.patient_gender === "M" ? "Male" : rx.patient_gender === "F" ? "Female" : "Other"} · ID {rx.patient_id}
            </p>
          </div>
          <div className="sm:text-right">
            <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
              {t.doctor.prescription.doctorLabel}
            </p>
            <p className="text-base font-semibold">{rx.doctor_name}</p>
            <p className="text-xs text-muted-foreground">
              {t.doctor.prescription.regNoLabel} {rx.doctor_reg_no}
            </p>
          </div>
        </section>

        {/* Diagnosis */}
        {(rx.diagnosis || rx.icd10_codes.length > 0) && (
          <section className="mb-6">
            <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground mb-1">
              {t.doctor.prescription.diagnosis}
            </p>
            <p className="text-sm">{rx.diagnosis || "—"}</p>
            {rx.icd10_codes.length > 0 && (
              <p className="text-[11px] text-muted-foreground font-mono mt-0.5">
                {rx.icd10_codes.join(", ")}
              </p>
            )}
          </section>
        )}

        {/* Drugs */}
        <section className="mb-8">
          <p className="text-2xl font-serif italic text-primary mb-3">℞</p>
          <ol className="space-y-3">
            {rx.drugs.map((d, i) => (
              <li key={i} className="border-l-2 border-primary/30 pl-3">
                <p className="text-sm font-semibold">
                  {i + 1}. {d.name}
                </p>
                <p className="text-xs text-muted-foreground">
                  Dose: <span className="text-foreground">{d.dose}</span>
                  {" · "}Frequency: <span className="text-foreground">{d.frequency}</span>
                  {" · "}Route: <span className="text-foreground">{t.doctor.prescription.routes[d.route]}</span>
                  {" · "}Duration: <span className="text-foreground">{d.duration}</span>
                </p>
                {d.instructions && (
                  <p className="text-[11px] italic mt-0.5 text-muted-foreground">
                    Instructions: {d.instructions}
                  </p>
                )}
              </li>
            ))}
          </ol>
        </section>

        {/* Interaction note */}
        {rx.interaction_result &&
          (rx.interaction_result.interactions.length > 0 ||
           rx.interaction_result.allergy_conflicts.length > 0) && (
          <section className="mb-6 rounded-md border-l-2 border-amber-400 bg-amber-50/50 px-3 py-2">
            <p className="text-[10px] font-bold uppercase tracking-wider text-amber-700 mb-1">
              Drug interaction note (AI-checked)
            </p>
            <ul className="text-xs space-y-1 text-amber-900">
              {rx.interaction_result.allergy_conflicts.map((c, i) => (
                <li key={`a-${i}`}>
                  ⚠ <span className="font-medium">{c.drug}</span> conflicts with allergy <span className="font-medium">{c.allergy}</span> ({c.severity})
                </li>
              ))}
              {rx.interaction_result.interactions.map((it, i) => (
                <li key={`i-${i}`}>
                  • <span className="font-medium">{it.drugs.join(" + ")}</span> — {it.description}
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* Signature */}
        <footer className="mt-12 pt-6 border-t flex items-end justify-between gap-4">
          <div className="text-[10px] text-muted-foreground max-w-md leading-relaxed">
            This prescription is valid only with the doctor's signature and
            registration number above. Verify medication interactions with
            your pharmacist. Keep out of reach of children.
          </div>
          <div className="text-right">
            <div className="border-b border-foreground w-48 h-10 mb-1" aria-hidden />
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Doctor's Signature
            </p>
            {rx.signed_at && (
              <p className="text-[10px] text-muted-foreground tabular-nums mt-1">
                Signed {formatDateTime(rx.signed_at)}
              </p>
            )}
          </div>
        </footer>
      </div>
    </div>
  );
}
