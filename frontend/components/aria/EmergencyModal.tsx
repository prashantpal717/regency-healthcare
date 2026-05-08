"use client";

import { Phone, AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";

const EMERGENCY_NUMBERS = [
  { city: "Kanpur", number: "0512-1234567" },
  { city: "Lucknow", number: "0522-7654321" },
  { city: "Gorakhpur", number: "0551-9876543" },
];

interface Props {
  onClose: () => void;
}

export function EmergencyModal({ onClose }: Props) {
  const { t } = useI18n();

  return (
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center p-4"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="emergency-title"
    >
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/70"
        onClick={onClose}
        aria-hidden
      />
      {/* Panel */}
      <div className="relative z-10 w-full max-w-sm rounded-xl bg-red-600 text-white p-6 shadow-2xl animate-in zoom-in-95 duration-200">
        <div className="flex flex-col items-center text-center gap-4">
          <div className="h-16 w-16 rounded-full bg-white/20 flex items-center justify-center animate-pulse">
            <AlertTriangle className="h-8 w-8" aria-hidden />
          </div>
          <div>
            <h2 id="emergency-title" className="text-xl font-bold">
              {t.aria.emergency.title}
            </h2>
            <p className="mt-1 text-sm text-red-100">{t.aria.emergency.subtitle}</p>
          </div>

          <div className="w-full space-y-2">
            {EMERGENCY_NUMBERS.map(({ city, number }) => (
              <a
                key={city}
                href={`tel:${number.replace(/-/g, "")}`}
                className="flex items-center justify-between w-full rounded-lg bg-white/20 hover:bg-white/30 transition-colors px-4 py-3"
              >
                <span className="font-semibold">{city}</span>
                <span className="flex items-center gap-2">
                  <Phone className="h-4 w-4" aria-hidden />
                  {number}
                </span>
              </a>
            ))}
          </div>

          <Button
            variant="outline"
            className="w-full bg-transparent border-white text-white hover:bg-white/20 hover:text-white"
            onClick={onClose}
          >
            {t.common.close}
          </Button>
        </div>
      </div>
    </div>
  );
}
