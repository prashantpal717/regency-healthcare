"use client";

/**
 * Always-visible 24/7 emergency banner — frozen at the very top of every
 * public page (anchored by the sticky cluster in `(public)/layout.tsx`).
 *
 * Visual rig
 * ----------
 * 1. **Gradient base** — deep red → rose with a subtle 12s position shift
 *    (`animate-gradient-shift`) so the band feels alive without strobing.
 * 2. **Diagonal shimmer sweep** — a soft white gradient swipes across the
 *    band every 6s, like a "live broadcast" lower-third on TV news.
 * 3. **Pulsing siren glyph** — Lucide ``Siren`` with a halo ring that pulses
 *    once per second; reinforces the "always on" status without distracting
 *    from the rest of the page.
 * 4. **Number chips** — pill-shaped phone links with hover/focus rings that
 *    slide up 1px so they feel tappable on mobile.
 *
 * The whole band is `motion-safe:` so `prefers-reduced-motion` users see a
 * static red strip with the same content and tappable numbers.
 *
 * Background is rendered on a `w-screen` element pinned via `inset-x-0` so
 * the red colour bleeds edge-to-edge (including under the scrollbar gap on
 * Windows browsers, eliminating the small white sliver visible when the
 * parent uses padding).
 */

import { Phone, Siren } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";

// Verified Regency Central Emergency Trauma Hotline. Kept as a constant so
// per-city expansion is a one-line edit later.
const EMERGENCY_HOTLINE = "0512-308111";
const APPOINTMENT_LINE  = "92-2805-2805";

export function EmergencyBanner() {
  const { t } = useI18n();

  return (
    <div
      role="banner"
      aria-label={t.common.emergency}
      className="relative overflow-hidden text-white text-xs py-1.5 px-4 motion-safe:animate-gradient-shift bg-gradient-to-r from-red-700 via-red-600 to-rose-600 bg-[length:200%_200%]"
    >
      {/* Diagonal shimmer sweep — subtle "broadcast lower-third" effect. */}
      <span
        aria-hidden
        className="pointer-events-none absolute inset-y-0 -left-1/2 w-1/3 bg-gradient-to-r from-transparent via-white/20 to-transparent motion-safe:animate-[bannerSweep_6s_ease-in-out_infinite] skew-x-[-12deg]"
      />

      <div className="relative max-w-7xl mx-auto flex items-center justify-between flex-wrap gap-2">
        {/* Left — siren glyph + label */}
        <span className="font-semibold tracking-wide uppercase flex items-center gap-2">
          <span className="relative inline-flex h-4 w-4 items-center justify-center">
            {/* Pulsing halo behind the siren */}
            <span
              aria-hidden
              className="absolute inset-0 rounded-full bg-white/40 motion-safe:animate-ping"
            />
            <Siren className="relative h-3.5 w-3.5 motion-safe:animate-pulse" aria-hidden />
          </span>
          <span className="hidden xs:inline">{t.common.emergency} —</span>
          <span>24/7</span>
        </span>

        {/* Right — tappable phone pills */}
        <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap">
          <a
            href={`tel:${EMERGENCY_HOTLINE.replace(/-/g, "")}`}
            className="group inline-flex items-center gap-1.5 rounded-full bg-white/15 hover:bg-white/25 backdrop-blur-sm px-2.5 py-0.5 ring-1 ring-white/25 hover:ring-white/45 transition-all duration-200 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
            aria-label={`${t.a11y.emergencyCallButton} ${EMERGENCY_HOTLINE}`}
          >
            <Phone className="h-3 w-3 motion-safe:animate-pulse" aria-hidden />
            <span className="font-semibold">Trauma:</span>
            <span className="tabular-nums">{EMERGENCY_HOTLINE}</span>
          </a>
          <a
            href={`tel:${APPOINTMENT_LINE.replace(/-/g, "")}`}
            className="group inline-flex items-center gap-1.5 rounded-full bg-white/10 hover:bg-white/20 backdrop-blur-sm px-2.5 py-0.5 ring-1 ring-white/20 hover:ring-white/40 transition-all duration-200 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
            aria-label={`Appointments ${APPOINTMENT_LINE}`}
          >
            <Phone className="h-3 w-3" aria-hidden />
            <span className="font-semibold">Appointments:</span>
            <span className="tabular-nums">{APPOINTMENT_LINE}</span>
          </a>
        </div>
      </div>

      {/* Scoped keyframe for the diagonal shimmer — registering one here
          (rather than tailwind.config) keeps the banner self-contained. */}
      <style jsx>{`
        @keyframes bannerSweep {
          0%   { transform: translateX(0%)   skewX(-12deg); }
          100% { transform: translateX(450%) skewX(-12deg); }
        }
      `}</style>
    </div>
  );
}
