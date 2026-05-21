"use client";

/**
 * Regency Healthcare brand system.
 *
 * Composed of three exports:
 *   - `LogoMark` — the badge alone (squircle + monogram)
 *   - `LogoText` — the wordmark alone (REGENCY HEALTHCARE + tagline)
 *   - `LogoFull` — the canonical mark+wordmark lock-up
 *
 * Design language
 * ---------------
 * The badge is a **solid gradient squircle** — a confident, app-icon-grade
 * shape that holds its presence at any size from 24 px to 200 px. The "R+H"
 * monogram sits in white inside the badge with a medical cross between the
 * letters, and the cross beats subtly on the same 3 s cycle that powers the
 * heartbeat motif elsewhere in the product.
 *
 * The wordmark uses a precise typographic hierarchy:
 *   - REGENCY    — slate gradient, wide letter-spacing, all caps
 *   - HEALTHCARE — brand gradient (blue → cyan), tight letter-spacing, all caps
 *   - tagline    — uppercase, muted, ultra-wide letter-spacing, ultra-small
 *
 * A small "indicator bar" (the same blue→cyan gradient as HEALTHCARE) sits
 * just before HEALTHCARE — replaces the old underline and gives the wordmark
 * a sharp brand "tick" that doesn't compete with the type itself.
 *
 * Accessibility
 * -------------
 * - All motion uses the `motion-safe:` Tailwind prefix → users with
 *   `prefers-reduced-motion: reduce` see a static but still polished mark.
 * - SVG gradient + filter IDs are `useId()`-suffixed so multiple instances
 *   on one page never collide.
 * - `aria-hidden` on the SVG (decorative); brand text is real text so it's
 *   selectable and search-engine-readable.
 */

import { useId } from "react";
import { cn } from "@/lib/utils";

// ─── LogoMark ────────────────────────────────────────────────────────────────

interface LogoMarkProps {
  className?: string;
  size?: "sm" | "md" | "lg" | "xl";
  /** Disable motion entirely (e.g. print stylesheets, static thumbnails). */
  animate?: boolean;
}

// Square aspect — the squircle holds equally well at 32 px (header) or
// 80 px (login hero). Sizes are calibrated against the wordmark sizes
// in LogoText so LogoFull always feels balanced.
const SIZES = {
  sm: "h-9 w-9",
  md: "h-11 w-11",
  lg: "h-16 w-16",
  xl: "h-24 w-24",
} as const;

export function LogoMark({ className, size = "md", animate = true }: LogoMarkProps) {
  const uid = useId().replace(/:/g, "");

  return (
    <svg
      viewBox="0 0 100 100"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={cn(SIZES[size], "shrink-0", className)}
      aria-hidden
    >
      <defs>
        {/* Primary brand gradient — deep blue corner to cyan corner.
            45° angle gives the badge a sense of forward motion. */}
        <linearGradient id={`badge-${uid}`} x1="10" y1="0" x2="90" y2="100" gradientUnits="userSpaceOnUse">
          <stop offset="0%"   stopColor="#1E40AF" />
          <stop offset="55%"  stopColor="#2563EB" />
          <stop offset="100%" stopColor="#06B6D4" />
        </linearGradient>

        {/* Subtle "glass" highlight at the top half of the squircle.
            Drops to fully transparent at the midline. */}
        <linearGradient id={`gloss-${uid}`} x1="50" y1="3" x2="50" y2="55" gradientUnits="userSpaceOnUse">
          <stop offset="0%"   stopColor="#FFFFFF" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0" />
        </linearGradient>

        {/* Soft, subtle glow used by the heartbeat pulse so it reads
            against the deep blue background without going neon. */}
        <filter id={`pulseGlow-${uid}`} x="-20%" y="-100%" width="140%" height="300%">
          <feGaussianBlur stdDeviation="1.2" result="b" />
          <feMerge>
            <feMergeNode in="b" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>

        {/* Drop shadow under the squircle — lifts the badge off the page. */}
        <filter id={`shadow-${uid}`} x="-20%" y="-10%" width="140%" height="140%">
          <feGaussianBlur in="SourceAlpha" stdDeviation="2.5" />
          <feOffset dy="3" result="s" />
          <feComponentTransfer><feFuncA type="linear" slope="0.22" /></feComponentTransfer>
          <feMerge>
            <feMergeNode />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {/* ─── Squircle base ──────────────────────────────────────────── */}

      {/* Main gradient fill */}
      <g filter={`url(#shadow-${uid})`}>
        <rect x="4" y="4" width="92" height="92" rx="22" ry="22" fill={`url(#badge-${uid})`} />
      </g>

      {/* Glass highlight overlay (top half only — masked by the same rx) */}
      <rect x="4" y="4" width="92" height="46" rx="22" ry="22" fill={`url(#gloss-${uid})`} />

      {/* Thin inner border for crisp definition */}
      <rect
        x="6" y="6" width="88" height="88" rx="20" ry="20"
        fill="none" stroke="#FFFFFF" strokeWidth="0.6" opacity="0.28"
      />

      {/* ─── R + Cross + H monogram (white, centred) ───────────────── */}
      {/* Translate + scale anchors the existing letterforms to the new
          100 × 100 viewBox at ~60% of the badge width. */}
      <g transform="translate(-22, -16) scale(0.66)" fill="#FFFFFF">
        {/* Letter R */}
        <path d="M66 68h22c10 0 18 7 18 16.5 0 8-5 14-13 16L107 130H93L81 104h-2v26H66V68z M79 78v16h8c5.5 0 9-3.5 9-8s-3.5-8-9-8H79z" />

        {/* Medical cross — heart-beat animation */}
        <g
          style={{ transformOrigin: "102.75px 99.75px" }}
          className={animate ? "motion-safe:animate-heart-beat" : undefined}
        >
          <rect x="100" y="86" width="5.5" height="27" rx="2" />
          <rect x="90"  y="96" width="25"  height="5.5" rx="2" />
        </g>

        {/* Letter H */}
        <path d="M116 68h12v26h14V68h12v62h-12V105h-14v25h-12V68z" />
      </g>

      {/* ─── Heartbeat tick along the bottom of the badge ──────────── */}
      {/* A short P-QRS-T wave hugs the bottom interior so the badge
          subtly reads as "live monitor". Faint background trace +
          bright pulse that sweeps left-to-right on the same 3 s cycle. */}
      <polyline
        points="22,84 36,84 40,80 44,90 48,78 52,84 78,84"
        stroke="#FFFFFF"
        strokeWidth="1.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
        opacity="0.35"
      />
      <polyline
        points="22,84 36,84 40,80 44,90 48,78 52,84 78,84"
        stroke="#67E8F9"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
        pathLength={100}
        strokeDasharray="14 100"
        strokeDashoffset={animate ? 100 : 0}
        filter={`url(#pulseGlow-${uid})`}
        className={animate ? "motion-safe:animate-ecg-sweep" : undefined}
      />
    </svg>
  );
}

// ─── LogoText ────────────────────────────────────────────────────────────────

interface LogoTextProps {
  className?: string;
  size?: "sm" | "md" | "lg" | "xl";
  /** Show the "Bharose Ka Specialist" tagline beneath the wordmark. */
  tagline?: boolean;
  /** Toggle gradient-shift animation on HEALTHCARE. */
  animate?: boolean;
}

// Each size pairs a wordmark size with a proportional tagline + indicator.
const TEXT_SIZES = {
  sm: { name: "text-xs",   tagline: "text-[6.5px]", bar: "h-2.5" },
  md: { name: "text-sm",   tagline: "text-[7.5px]", bar: "h-3"   },
  lg: { name: "text-lg",   tagline: "text-[9px]",   bar: "h-4"   },
  xl: { name: "text-2xl",  tagline: "text-[11px]",  bar: "h-5"   },
} as const;

export function LogoText({
  className,
  size = "md",
  tagline = true,
  animate = true,
}: LogoTextProps) {
  const sz = TEXT_SIZES[size];

  return (
    <div className={cn("flex flex-col leading-none", className)}>
      {/* Wordmark row: REGENCY · indicator · HEALTHCARE */}
      <div className={cn(sz.name, "flex items-center gap-1.5 font-extrabold tracking-tight whitespace-nowrap")}>
        {/* REGENCY — slate gradient, slightly wider tracking for sophistication */}
        <span
          className={cn(
            "bg-clip-text text-transparent bg-gradient-to-br from-slate-700 to-slate-900",
            "dark:from-slate-200 dark:to-slate-50",
            "tracking-[0.02em]",
          )}
        >
          REGENCY
        </span>

        {/* Indicator bar — replaces the old underline with a vertical
            brand "tick" between the two words. Scales up on group-hover. */}
        <span
          aria-hidden
          className={cn(
            sz.bar,
            "w-[2px] rounded-full bg-gradient-to-b from-blue-500 to-cyan-400",
            "transition-transform duration-500 ease-out origin-center",
            animate && "group-hover:scale-y-125",
          )}
        />

        {/* HEALTHCARE — brand gradient with slow shift */}
        <span
          className={cn(
            "bg-clip-text text-transparent bg-gradient-to-r from-blue-700 via-blue-500 to-cyan-500",
            animate && "bg-[length:200%_auto] motion-safe:animate-gradient-shift",
            "tracking-[-0.005em]",
          )}
        >
          HEALTHCARE
        </span>
      </div>

      {tagline && (
        <span
          className={cn(
            sz.tagline,
            "mt-1.5 font-semibold tracking-[0.28em] text-muted-foreground uppercase",
          )}
        >
          Bharose Ka Specialist
        </span>
      )}
    </div>
  );
}

// ─── LogoFull ────────────────────────────────────────────────────────────────

/**
 * Full lock-up: badge + wordmark. The wrapping `group` enables hover-driven
 * effects (e.g. the indicator bar's scale, future hover micro-interactions
 * on the badge). Use this when both pieces of the brand belong together.
 */
export function LogoFull({
  className,
  size = "md",
  tagline = true,
}: {
  className?: string;
  size?: "sm" | "md" | "lg" | "xl";
  tagline?: boolean;
}) {
  return (
    <div className={cn("group inline-flex items-center gap-3", className)}>
      <LogoMark size={size} />
      <LogoText size={size} tagline={tagline} />
    </div>
  );
}
