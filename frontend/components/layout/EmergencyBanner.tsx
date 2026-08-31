"use client";

/**
 * Always-visible 24/7 emergency access strip — frozen at the top of every
 * public page via the sticky cluster in `(public)/layout.tsx`.
 *
 * Design philosophy
 * -----------------
 * The earlier revision used a saturated red gradient with a shimmer sweep
 * and a pulsing siren. That reads as ALARM 24/7 — exactly the wrong
 * signal for a healthcare brand whose job is to project calm confidence.
 * World-class hospital sites reserve red exclusively for *active*
 * emergencies (ER signage, ambulance livery) and use trustworthy
 * deep-blue / slate tones for ambient chrome.
 *
 * This revision:
 *   • Base band is a deep slate-900 → slate-800 → blue-950 gradient. Reads
 *     as "professional, premium, in-control". Subliminal stress: zero.
 *   • The trauma hotline still gets a contained crimson pill so it's
 *     instantly findable in a real emergency — but the red is *bounded*
 *     to the actionable element, not the whole strip.
 *   • The appointment line is a calm cyan pill — same brand colour as
 *     the rest of the site, signalling "this is also a normal path".
 *   • Steady icons (no `animate-pulse` on the siren, no shimmer sweep).
 *     A single 1.5 px pulsing dot beside "24/7" provides the only
 *     ambient motion — quiet evidence the line is live.
 *
 * Result: visitors can scan the bar, register that emergency help is
 * available, and move on without absorbing visual stress.
 */

import { Phone, Siren } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";

const EMERGENCY_HOTLINE = "8127-248127";
const APPOINTMENT_LINE  = "8127-24-8127";

export function EmergencyBanner() {
  const { t } = useI18n();

  return (
    <div
      role="banner"
      aria-label={t.common.emergency}
      className="relative text-white text-xs py-1.5 px-4 bg-gradient-to-r from-slate-900 via-slate-800 to-blue-950"
    >
      {/* Thin top hairline in brand cyan — a subtle "we are healthcare"
          accent line that ties the chrome to the rest of the site. */}
      <span
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-cyan-400/40 to-transparent"
      />

      <div className="relative max-w-7xl mx-auto flex items-center justify-between flex-wrap gap-2">
        {/* Left — "24/7 emergency line" label with a quiet live indicator. */}
        <span className="font-semibold tracking-wide uppercase flex items-center gap-2 text-white/85">
          <span className="relative inline-flex h-1.5 w-1.5">
            {/* Single subtle pulsing dot — the ONLY ambient motion in this
                strip. Conveys "live" without screaming "alarm". */}
            <span aria-hidden className="absolute inline-flex h-full w-full rounded-full bg-cyan-400/70 motion-safe:animate-ping" />
            <span aria-hidden className="relative inline-flex h-1.5 w-1.5 rounded-full bg-cyan-400" />
          </span>
          <Siren className="h-3.5 w-3.5 text-white/70" aria-hidden />
          <span className="hidden xs:inline">{t.common.emergency} · 24/7</span>
          <span className="xs:hidden">24/7</span>
        </span>

        {/* Right — phone pills. Red is *contained* to the trauma number
            because that's the only element that should communicate
            urgency; the rest of the strip stays calm slate. */}
        <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap">
          <a
            href={`tel:${EMERGENCY_HOTLINE.replace(/-/g, "")}`}
            className="group inline-flex items-center gap-1.5 rounded-full bg-rose-600 hover:bg-rose-500 px-2.5 py-0.5 ring-1 ring-rose-400/60 hover:ring-rose-300 transition-all duration-200 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
            aria-label={`${t.a11y.emergencyCallButton} ${EMERGENCY_HOTLINE}`}
          >
            <Phone className="h-3 w-3" aria-hidden />
            <span className="font-semibold">Trauma:</span>
            <span className="tabular-nums">{EMERGENCY_HOTLINE}</span>
          </a>
          <a
            href={`tel:${APPOINTMENT_LINE.replace(/-/g, "")}`}
            className="group inline-flex items-center gap-1.5 rounded-full bg-cyan-500/15 hover:bg-cyan-500/25 backdrop-blur-sm px-2.5 py-0.5 ring-1 ring-cyan-400/40 hover:ring-cyan-300/60 transition-all duration-200 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white text-cyan-100"
            aria-label={`Appointments ${APPOINTMENT_LINE}`}
          >
            <Phone className="h-3 w-3" aria-hidden />
            <span className="font-semibold">Appointments:</span>
            <span className="tabular-nums">{APPOINTMENT_LINE}</span>
          </a>
        </div>
      </div>
    </div>
  );
}
