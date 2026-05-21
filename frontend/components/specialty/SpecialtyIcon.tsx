"use client";

/**
 * Specialty iconography + per-discipline colour theme.
 *
 * The seed data ships `icon_name` as a lowercase Lucide identifier ("heart",
 * "brain", …). The previous home page mapped those to emoji, but emoji
 * render inconsistently across operating systems AND many of the natural
 * choices are wrong anatomically (Pulmonology → 💨 is wind, Nephrology →
 * 🧬 is DNA, etc.). This module replaces the emoji layer with:
 *
 *   1. **Anatomically correct Lucide icons** where they exist — HeartPulse
 *      for cardiology, Brain for neurology, Bone for orthopedics, Baby for
 *      pediatrics, Stethoscope for general medicine, Siren for emergency.
 *   2. **Hand-drawn SVG icons** for the disciplines Lucide doesn't cover —
 *      Lungs (pulmonology), Stomach (gastroenterology), Kidney (nephrology),
 *      Ribbon (oncology), Venus (gynecology), FlaskConical for hormones
 *      (endocrinology).
 *   3. **A per-specialty colour theme** — text colour, gradient wash,
 *      ring colour, glow shadow — so each card reads as a distinct
 *      discipline rather than 12 blue cards.
 *
 * Both /home `SpecialtiesSection` and /specialties page consume this so a
 * "Cardiology" card looks identical everywhere.
 */

import {
  HeartPulse, Brain, Bone, Baby, Stethoscope, Siren, FlaskConical,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ── Custom medical SVGs ─────────────────────────────────────────────────────
// All drawn in Lucide's 24×24 / strokeWidth=1.8 vocabulary so they sit
// comfortably alongside the Lucide imports above.

type SvgProps = React.SVGProps<SVGSVGElement>;

const baseSvg = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

function Lungs(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Trachea + carina */}
      <path d="M12 3v8" />
      <path d="M12 11c-1 0-1.5 0.8-2 1.5" />
      <path d="M12 11c1 0 1.5 0.8 2 1.5" />
      {/* Left lung */}
      <path d="M10 12.5c-2 0.5-3.2 2-3.8 4.2-0.6 2.2-0.2 4.3 1.3 4.8 1 0.3 1.8 0 2.5-0.8 0.5-0.7 0.7-1.6 0.7-2.6V13c0-0.3-0.2-0.6-0.7-0.5z" />
      {/* Right lung */}
      <path d="M14 12.5c2 0.5 3.2 2 3.8 4.2 0.6 2.2 0.2 4.3-1.3 4.8-1 0.3-1.8 0-2.5-0.8-0.5-0.7-0.7-1.6-0.7-2.6V13c0-0.3 0.2-0.6 0.7-0.5z" />
    </svg>
  );
}

function Stomach(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Esophagus stub */}
      <path d="M9 3v3" />
      {/* Stomach body — J-shape with fundus */}
      <path d="M9 6c-2 0.5-3.5 1.8-4 4-0.5 2 0 4 1.5 5.5C8 17 10 18 12.5 18c2 0 4-0.8 5-2.5 0.8-1.3 1-3 0-4.2-0.8-1-2-1.3-3-1.3" />
      {/* Pyloric outlet */}
      <path d="M16 18c0.5 1 0 2-1 2.3" />
      {/* Subtle inner curve */}
      <path d="M11 11c1 0.5 2 0.5 3 0" opacity="0.5" />
    </svg>
  );
}

function Kidney(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Kidney bean silhouette */}
      <path d="M15 4c3 0 5 2.5 5 7s-2.5 9-7 9-7-3-7-7 2.5-7 6-7c1.2 0 2.2 0.6 2.5 1.5 0.3 0.8 0.2 1.5-0.2 2.2-0.4 0.7-1 1-1.6 1-0.5 0-0.9-0.2-1.1-0.6" />
      {/* Renal pelvis hint */}
      <path d="M13 11c0.6 0.4 1 1 1 1.7" opacity="0.55" />
    </svg>
  );
}

function Ribbon(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Awareness loop top */}
      <path d="M12 4c-2.5 0-4 1.5-4 3.5 0 1.3 0.6 2.3 1.5 3l3 4.5-3 6 2.5-1.5L12 17l2 2.5 2.5 1.5-3-6 3-4.5c0.9-0.7 1.5-1.7 1.5-3 0-2-1.5-3.5-4-3.5z" />
      {/* Inner highlight */}
      <path d="M12 6.5v6" opacity="0.5" />
    </svg>
  );
}

function Venus(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Female circle */}
      <circle cx="12" cy="8.5" r="5" />
      {/* Vertical stem */}
      <line x1="12" y1="13.5" x2="12" y2="21" />
      {/* Cross bar */}
      <line x1="9" y1="18" x2="15" y2="18" />
    </svg>
  );
}

// ── Theme registry ──────────────────────────────────────────────────────────

export interface SpecialtyTheme {
  Icon: LucideIcon | React.FC<SvgProps>;
  /** Tailwind text-colour class for the icon glyph (e.g. `text-rose-600`). */
  fg: string;
  /** Background gradient classes for the icon chip (e.g. `from-rose-500/20 to-rose-500/5`). */
  bg: string;
  /** Hover ring colour class (e.g. `hover:ring-rose-500/40`). */
  ring: string;
  /** Hover shadow glow class (e.g. `hover:shadow-rose-500/20`). */
  glow: string;
  /** Tailwind colour name used to build chip background tints at runtime. */
  hueName: string;
}

// Map from specialty slug → theme. Add new specialties here; the home and
// /specialties pages pick them up automatically.
const SPECIALTY_THEMES: Record<string, SpecialtyTheme> = {
  cardiology: {
    Icon: HeartPulse,
    fg: "text-rose-600",
    bg: "from-rose-500/20 to-rose-500/5",
    ring: "hover:ring-rose-500/40",
    glow: "hover:shadow-rose-500/20",
    hueName: "rose",
  },
  neurology: {
    Icon: Brain,
    fg: "text-purple-600",
    bg: "from-purple-500/20 to-purple-500/5",
    ring: "hover:ring-purple-500/40",
    glow: "hover:shadow-purple-500/20",
    hueName: "purple",
  },
  orthopedics: {
    Icon: Bone,
    fg: "text-amber-600",
    bg: "from-amber-500/20 to-amber-500/5",
    ring: "hover:ring-amber-500/40",
    glow: "hover:shadow-amber-500/20",
    hueName: "amber",
  },
  gastroenterology: {
    Icon: Stomach,
    fg: "text-emerald-600",
    bg: "from-emerald-500/20 to-emerald-500/5",
    ring: "hover:ring-emerald-500/40",
    glow: "hover:shadow-emerald-500/20",
    hueName: "emerald",
  },
  pulmonology: {
    Icon: Lungs,
    fg: "text-sky-600",
    bg: "from-sky-500/20 to-sky-500/5",
    ring: "hover:ring-sky-500/40",
    glow: "hover:shadow-sky-500/20",
    hueName: "sky",
  },
  endocrinology: {
    Icon: FlaskConical,
    fg: "text-indigo-600",
    bg: "from-indigo-500/20 to-indigo-500/5",
    ring: "hover:ring-indigo-500/40",
    glow: "hover:shadow-indigo-500/20",
    hueName: "indigo",
  },
  nephrology: {
    Icon: Kidney,
    fg: "text-teal-600",
    bg: "from-teal-500/20 to-teal-500/5",
    ring: "hover:ring-teal-500/40",
    glow: "hover:shadow-teal-500/20",
    hueName: "teal",
  },
  oncology: {
    Icon: Ribbon,
    fg: "text-fuchsia-600",
    bg: "from-fuchsia-500/20 to-fuchsia-500/5",
    ring: "hover:ring-fuchsia-500/40",
    glow: "hover:shadow-fuchsia-500/20",
    hueName: "fuchsia",
  },
  gynecology: {
    Icon: Venus,
    fg: "text-pink-600",
    bg: "from-pink-500/20 to-pink-500/5",
    ring: "hover:ring-pink-500/40",
    glow: "hover:shadow-pink-500/20",
    hueName: "pink",
  },
  pediatrics: {
    Icon: Baby,
    fg: "text-cyan-600",
    bg: "from-cyan-500/20 to-cyan-500/5",
    ring: "hover:ring-cyan-500/40",
    glow: "hover:shadow-cyan-500/20",
    hueName: "cyan",
  },
  "general-medicine": {
    Icon: Stethoscope,
    fg: "text-blue-600",
    bg: "from-blue-500/20 to-blue-500/5",
    ring: "hover:ring-blue-500/40",
    glow: "hover:shadow-blue-500/20",
    hueName: "blue",
  },
  emergency: {
    Icon: Siren,
    fg: "text-red-600",
    bg: "from-red-500/20 to-red-500/5",
    ring: "hover:ring-red-500/40",
    glow: "hover:shadow-red-500/20",
    hueName: "red",
  },
};

const DEFAULT_THEME: SpecialtyTheme = {
  Icon: Stethoscope,
  fg: "text-blue-600",
  bg: "from-blue-500/20 to-blue-500/5",
  ring: "hover:ring-blue-500/40",
  glow: "hover:shadow-blue-500/20",
  hueName: "blue",
};

/** Slugify "General Medicine" → "general-medicine". */
function slugify(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

export function getSpecialtyTheme(name: string): SpecialtyTheme {
  return SPECIALTY_THEMES[slugify(name)] ?? DEFAULT_THEME;
}

// ── Reusable icon chip ──────────────────────────────────────────────────────

interface SpecialtyIconChipProps {
  /** Specialty name (English) — used to pick the theme. */
  name: string;
  /** Visual size of the chip. */
  size?: "sm" | "md" | "lg";
  className?: string;
  /**
   * Whether the parent has `group` and the chip should react to hover.
   * Defaults to true — the only common case is "card uses group, chip
   * scales/glows on group hover".
   */
  interactive?: boolean;
}

const CHIP_SIZE = {
  sm: { box: "h-10 w-10", icon: "h-5 w-5" },
  md: { box: "h-14 w-14", icon: "h-7 w-7" },
  lg: { box: "h-16 w-16", icon: "h-8 w-8" },
} as const;

/**
 * Squircle chip containing the specialty icon. Background is a tinted
 * gradient matching the specialty colour theme; on `group-hover` the chip
 * scales 1.1× and the icon scales 1.1× independently, giving it a tiny
 * "lifting out of the card" feel.
 */
export function SpecialtyIconChip({
  name,
  size = "md",
  className,
  interactive = true,
}: SpecialtyIconChipProps) {
  const theme = getSpecialtyTheme(name);
  const Icon = theme.Icon;
  const sz = CHIP_SIZE[size];

  return (
    <div
      className={cn(
        sz.box,
        "relative rounded-2xl bg-gradient-to-br flex items-center justify-center ring-1 ring-inset",
        theme.bg,
        // Inner ring colour matches the chip tint (slightly darker boundary)
        "ring-current/10",
        // Hover transform — driven by the parent `group` so multiple icons
        // can sit in a card without each needing its own hover state.
        interactive && "transition-transform duration-300 group-hover:scale-110",
        className,
      )}
    >
      {/* Subtle inner glow */}
      <div
        aria-hidden
        className={cn(
          "absolute inset-1 rounded-xl bg-gradient-to-br opacity-40 blur-sm",
          theme.bg,
        )}
      />
      {/* Icon */}
      <Icon
        className={cn(
          sz.icon,
          theme.fg,
          "relative z-10",
          interactive && "transition-transform duration-300 group-hover:scale-110",
        )}
        aria-hidden
      />
    </div>
  );
}

/**
 * Bare icon — no chip wrapper. Used in nav lists / chips where the icon sits
 * directly on the surface without a tinted background.
 */
export function SpecialtyIcon({
  name,
  className,
  size = "md",
}: {
  name: string;
  className?: string;
  size?: "sm" | "md" | "lg";
}) {
  const theme = getSpecialtyTheme(name);
  const Icon = theme.Icon;
  const sizeClass = size === "sm" ? "h-4 w-4" : size === "lg" ? "h-6 w-6" : "h-5 w-5";
  return <Icon className={cn(sizeClass, theme.fg, className)} aria-hidden />;
}
