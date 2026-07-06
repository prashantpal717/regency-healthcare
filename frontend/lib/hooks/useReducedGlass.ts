"use client";

/**
 * useReducedGlass — solid-surface fallback for Aria's "Tile" glass redesign
 * (Phase 4).
 *
 * Most of this patient base is on mid/low-end Android phones, not flagship
 * hardware — a heavy `backdrop-filter: blur()` layer isn't free on those
 * devices, and some low-end GPUs render it poorly (banding, dropped frames).
 * This hook backs a manual toggle (persisted like the language preference —
 * not PII, just a rendering choice) and, once per browser, seeds a sensible
 * default from the Network Information API when it's available: a patient
 * on a detected slow connection (a proxy for older/budget hardware, since
 * the API doesn't expose device tier directly) starts with solid surfaces
 * instead of glass. After that first seed, it's purely the user's choice —
 * this never overrides an explicit toggle.
 *
 * Usage: `const [reducedGlass, setReducedGlass] = useReducedGlass();`
 * Consumers branch their `className` on `reducedGlass` (see `AriaWidget.tsx`)
 * rather than forking whole components.
 */

import { useEffect, useRef } from "react";
import { useAppStore } from "@/lib/store";

const AUTO_SEED_KEY = "aria_reduced_glass_auto_seeded";

export function useReducedGlass(): [boolean, (v: boolean) => void] {
  const reducedGlass = useAppStore((s) => s.reducedGlass);
  const setReducedGlass = useAppStore((s) => s.setReducedGlass);
  const seeded = useRef(false);

  useEffect(() => {
    if (seeded.current) return;
    seeded.current = true;
    if (typeof window === "undefined") return;
    // localStorage (not sessionStorage) — this must fire at most once ever
    // per browser, otherwise it would silently re-force `reducedGlass: true`
    // back on every new session for a slow connection, even after the
    // patient explicitly turned glass back on.
    if (window.localStorage.getItem(AUTO_SEED_KEY)) return;
    window.localStorage.setItem(AUTO_SEED_KEY, "1");

    const conn = (navigator as any).connection;
    const isSlow =
      Boolean(conn?.saveData) || ["slow-2g", "2g"].includes(conn?.effectiveType);
    if (isSlow) setReducedGlass(true);
  }, [setReducedGlass]);

  return [reducedGlass, setReducedGlass];
}
