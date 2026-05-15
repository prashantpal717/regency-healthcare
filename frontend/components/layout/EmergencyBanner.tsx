/**
 * Always-visible 24/7 emergency banner at the very top of public pages.
 *
 * Rendered above the Navbar by the `(public)` layout. Lists per-city
 * emergency phone numbers as `tel:` links so a tap on mobile dials the
 * nearest hospital immediately. The pulsing white dot is a deliberate
 * visual signal that the line is live.
 *
 * Not shown inside any authenticated portal — patients and staff already
 * have richer emergency UI within their respective workspaces.
 */

"use client";

import { Phone } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";

const EMERGENCY_NUMBERS = [
  { city: "Kanpur", number: "0512-1234567" },
  { city: "Lucknow", number: "0522-7654321" },
  { city: "Gorakhpur", number: "0551-9876543" },
];

export function EmergencyBanner() {
  const { t } = useI18n();

  return (
    <div
      className="bg-red-600 text-white text-xs py-1.5 px-4"
      role="banner"
      aria-label={t.common.emergency}
    >
      <div className="max-w-7xl mx-auto flex items-center justify-between flex-wrap gap-2">
        <span className="font-semibold tracking-wide uppercase flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-white animate-pulse" aria-hidden />
          {t.common.emergency} — 24/7
        </span>
        <div className="flex items-center gap-4 flex-wrap">
          {EMERGENCY_NUMBERS.map(({ city, number }) => (
            <a
              key={city}
              href={`tel:${number.replace(/-/g, "")}`}
              className="flex items-center gap-1 hover:underline focus-visible:underline"
              aria-label={`${t.a11y.emergencyCallButton} ${city}: ${number}`}
            >
              <Phone className="h-3 w-3" aria-hidden />
              <span className="font-medium">{city}:</span>
              <span>{number}</span>
            </a>
          ))}
        </div>
      </div>
    </div>
  );
}
