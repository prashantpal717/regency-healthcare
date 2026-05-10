"use client";

import { Printer } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";

interface PrescriptionPDFButtonProps {
  prescriptionId: string;
  variant?: "default" | "outline" | "ghost";
  size?: "sm" | "default";
}

/**
 * Opens a print-friendly view of the prescription in a new tab. The user can
 * then use the browser's "Save as PDF" option — works on every platform with
 * zero new dependencies. Backend ReportLab integration can replace this in
 * the future without changing the call-site.
 */
export function PrescriptionPDFButton({
  prescriptionId, variant = "outline", size = "sm",
}: PrescriptionPDFButtonProps) {
  const { t } = useI18n();
  return (
    <Button
      variant={variant}
      size={size}
      onClick={() =>
        window.open(`/doctor/prescriptions/${prescriptionId}/print`, "_blank", "noopener")
      }
    >
      <Printer className="h-3.5 w-3.5 mr-1.5" aria-hidden />
      {t.doctor.prescription.downloadPdf}
    </Button>
  );
}
