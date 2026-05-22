"use client";

/**
 * Specialty iconography + per-discipline colour theme.
 *
 * Goals:
 *   1. **Icon legibility for illiterate / low-literacy patients.** Every
 *      specialty's icon is either the literal organ (heart, brain, lungs,
 *      kidney, eye, ear, tooth) or a universally-recognised symbol (siren
 *      for emergency, microscope for pathology, awareness ribbon for
 *      oncology, baby for paediatrics). No specialty falls back to a
 *      generic stethoscope — that was the previous failure mode for the
 *      11 specialties added by the CSV importer.
 *   2. **2026 "futuristic medical" vibe.** Every chip has:
 *       • a slowly-rotating conic-gradient sheen behind the icon
 *         (``animate-aura-spin``) — reads as an AI-energy ring;
 *       • a soft breathing halo (``animate-aura-pulse``) that pulses every
 *         3.6 s — feels alive without being distracting;
 *       • a per-discipline colour theme — so the grid scans as 23 distinct
 *         disciplines, not 23 blue cards.
 *      All ambient motion is wrapped in ``motion-safe:`` so users with
 *      ``prefers-reduced-motion`` see a calm static chip.
 *   3. **Single source of truth.** Home page `SpecialtiesSection`, the
 *      `/specialties` browse grid, the `/doctors` quick-pick chips, and
 *      the `/portal/appointments/new` 3-step booking flow all consume
 *      this module so a "Cardiology" tile looks identical everywhere.
 *
 * Adding a new specialty:
 *   1. Drop the appropriate Lucide import (or write a small SVG below in
 *      Lucide's 24×24 / strokeWidth=1.8 vocabulary).
 *   2. Add an entry to ``SPECIALTY_THEMES`` keyed by the specialty's
 *      slug (lowercase, hyphenated).
 *   3. That's it — every consumer picks it up automatically.
 */

import {
  HeartPulse, Brain, Bone, Baby, Stethoscope, Siren, FlaskConical,
  Eye, Ear, Microscope,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ── Custom medical SVGs ─────────────────────────────────────────────────────
// All drawn in Lucide's 24×24 / strokeWidth=1.8 vocabulary so they sit
// comfortably alongside the Lucide imports above. Each is intentionally a
// recognisable silhouette — a patient who can't read English or Hindi
// should still understand what the icon depicts at thumbnail size.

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

/** Tooth — molar silhouette with two roots. Reads as "dentist" instantly. */
function Tooth(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Crown */}
      <path d="M8 4c-2 0-3 1.5-3 4 0 2 0.4 3 1 4.5l1.5 6c0.3 1.2 1 2 1.8 2 0.7 0 1.1-0.6 1.4-1.8L11.5 14c0.1-0.6 0.4-0.9 0.5-0.9 0.1 0 0.4 0.3 0.5 0.9l0.8 4.7c0.3 1.2 0.7 1.8 1.4 1.8 0.8 0 1.5-0.8 1.8-2l1.5-6c0.6-1.5 1-2.5 1-4.5 0-2.5-1-4-3-4-1.2 0-2 0.5-3 0.5s-1.8-0.5-3-0.5z" />
      {/* Subtle highlight (enamel curve) */}
      <path d="M9 7c1 1 5 1 6 0" opacity="0.4" />
    </svg>
  );
}

/** Skin layer — hand outline with three dermal layer dots. Used for
 *  dermatology. Hand is the most patient-recognised "skin" symbol. */
function SkinHand(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Palm + four fingers + thumb (simplified outline) */}
      <path d="M9 21c-1.2 0-2-1-2-2v-5c0-0.6-0.4-1-1-1s-1 0.4-1 1v2" />
      <path d="M9 14V5c0-0.6 0.4-1 1-1s1 0.4 1 1v8" />
      <path d="M11 13V4c0-0.6 0.4-1 1-1s1 0.4 1 1v9" />
      <path d="M13 13V5c0-0.6 0.4-1 1-1s1 0.4 1 1v9" />
      <path d="M15 14v-3c0-0.6 0.4-1 1-1s1 0.4 1 1v6c0 3-2 5-5 5h-2" />
      {/* Skin-layer dots over the palm — sells "skin condition" */}
      <circle cx="11.5" cy="17" r="0.45" fill="currentColor" opacity="0.7" />
      <circle cx="13.5" cy="18.5" r="0.4" fill="currentColor" opacity="0.55" />
      <circle cx="10" cy="19.5" r="0.35" fill="currentColor" opacity="0.45" />
    </svg>
  );
}

/** Radiology scan — square scan frame with crosshair + central scan
 *  line. Reads as "imaging / X-ray" without needing literacy. */
function ScanFrame(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Four corner brackets */}
      <path d="M4 8V5a1 1 0 0 1 1-1h3" />
      <path d="M16 4h3a1 1 0 0 1 1 1v3" />
      <path d="M20 16v3a1 1 0 0 1-1 1h-3" />
      <path d="M8 20H5a1 1 0 0 1-1-1v-3" />
      {/* Internal "scanning" line */}
      <line x1="6" y1="12" x2="18" y2="12" />
      {/* Subject silhouette inside frame (ribcage hint) */}
      <path d="M10 9c1 1 3 1 4 0" opacity="0.55" />
      <path d="M9.5 15c1.5 1 3.5 1 5 0" opacity="0.55" />
    </svg>
  );
}

/** Neurosurgery — brain outline with a small surgical cross marker
 *  bottom-right, distinguishing it from plain Neurology. */
function BrainCross(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Simplified brain outline */}
      <path d="M9 4.5c-1.5 0-3 1-3 3 0 0.5 0.2 1 0.5 1.5-1 0.5-1.5 1.5-1.5 2.5 0 1 0.5 2 1.5 2.5 0 1.5 1 3 2.5 3 0.7 0 1.3-0.2 1.8-0.6" />
      <path d="M15 4.5c1.5 0 3 1 3 3 0 0.5-0.2 1-0.5 1.5 1 0.5 1.5 1.5 1.5 2.5 0 1-0.5 2-1.5 2.5 0 1.5-1 3-2.5 3-0.7 0-1.3-0.2-1.8-0.6" />
      <path d="M12 4.5v12.5" opacity="0.6" />
      {/* Surgical cross marker — positions this as "neuro + surgery" */}
      <line x1="17" y1="19" x2="20.5" y2="19" />
      <line x1="18.75" y1="17.25" x2="18.75" y2="20.75" />
    </svg>
  );
}

/** Plastic surgery — face profile with two sparkle accents. The sparkle
 *  cues "aesthetic / cosmetic" without needing surgical imagery. */
function FaceSparkle(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Side-profile head */}
      <path d="M14 4c-3.5 0-6 2.5-6 5.5 0 1.5 0.5 2.5 1 3.5l-1 1.5c-0.3 0.5 0 1 0.5 1l1 0.2v2c0 1.3 1 2.3 2.3 2.3H14" />
      {/* Eye dot */}
      <circle cx="12.5" cy="10" r="0.6" fill="currentColor" />
      {/* Mouth */}
      <path d="M12 14c0.8 0.5 1.5 0.5 2.3 0" opacity="0.6" />
      {/* Sparkles — aesthetic cue */}
      <path d="M18 6l0.4 1 1 0.4-1 0.4L18 9l-0.4-1.2L16.5 7.4l1.1-0.4z" fill="currentColor" />
      <path d="M19 14l0.3 0.8 0.8 0.3-0.8 0.3L19 16.4l-0.3-1-0.8-0.3 0.8-0.3z" fill="currentColor" opacity="0.7" />
    </svg>
  );
}

/** Rheumatology — finger joint with a halo highlight to indicate
 *  inflammation. Recognisable as "joint pain" to lay viewers. */
function Joint(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Upper finger bone */}
      <path d="M10 3l0.5 6c0.1 1 0.8 1.8 1.5 2v0" />
      {/* Lower finger bone */}
      <path d="M12 11v0c0.7 0.2 1.4 1 1.5 2l0.5 6" />
      {/* Joint capsule (the knuckle) */}
      <circle cx="12" cy="11" r="2.5" />
      {/* Inflammation halo */}
      <circle cx="12" cy="11" r="4" opacity="0.35" strokeDasharray="2 2" />
    </svg>
  );
}

/** Urology — bladder pear-shape with a droplet underneath, immediately
 *  readable as "urinary system". */
function Bladder(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Ureter stubs (two tubes feeding in from top) */}
      <path d="M9.5 3v3" />
      <path d="M14.5 3v3" />
      {/* Bladder body — pear shape */}
      <path d="M7 11c0-3 2-5 5-5s5 2 5 5c0 2 0 4-1 5.5-1 1.5-2.5 2.5-4 2.5s-3-1-4-2.5C7 15 7 13 7 11z" />
      {/* Droplet underneath (urethra exit) */}
      <path d="M12 19c-0.6 0.7-1 1.3-1 2 0 0.6 0.5 1 1 1s1-0.4 1-1c0-0.7-0.4-1.3-1-2z" fill="currentColor" />
    </svg>
  );
}

/** Surgical gastroenterology — stomach with a small scalpel overlay
 *  to distinguish from plain Gastroenterology. */
function StomachScalpel(props: SvgProps) {
  return (
    <svg {...baseSvg} {...props}>
      {/* Same stomach body as Gastroenterology */}
      <path d="M9 3v3" />
      <path d="M9 6c-2 0.5-3.5 1.8-4 4-0.5 2 0 4 1.5 5.5C8 17 10 18 12.5 18c2 0 4-0.8 5-2.5 0.8-1.3 1-3 0-4.2-0.8-1-2-1.3-3-1.3" />
      {/* Scalpel — diagonal blade with handle to flag "surgical" */}
      <path d="M16 5l4 4-1.5 1.5-4-4z" />
      <line x1="14.5" y1="6.5" x2="13" y2="8" opacity="0.7" />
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

// Map from specialty slug → theme. Add new specialties here; the home,
// /specialties, /doctors, and /portal booking pages pick them up
// automatically. Slugs match what the backend ships in `Specialty.slug`.
const SPECIALTY_THEMES: Record<string, SpecialtyTheme> = {
  // ── Original 12 ────────────────────────────────────────────────────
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

  // ── 11 added by the CSV importer (Oct 2026) ──────────────────────
  // Each pairs an anatomically-literal glyph with a hue distinct from
  // its closest neighbour (e.g. neurosurgery uses violet so it reads
  // as its own discipline next to neurology's purple).
  ophthalmology: {
    Icon: Eye,
    fg: "text-sky-700",
    bg: "from-sky-400/25 to-sky-400/5",
    ring: "hover:ring-sky-500/40",
    glow: "hover:shadow-sky-500/20",
    hueName: "sky",
  },
  ent: {
    Icon: Ear,
    fg: "text-yellow-600",
    bg: "from-yellow-500/25 to-yellow-500/5",
    ring: "hover:ring-yellow-500/40",
    glow: "hover:shadow-yellow-500/20",
    hueName: "yellow",
  },
  dentistry: {
    Icon: Tooth,
    fg: "text-zinc-600",
    bg: "from-zinc-400/25 to-zinc-400/5",
    ring: "hover:ring-zinc-500/40",
    glow: "hover:shadow-zinc-500/20",
    hueName: "zinc",
  },
  dermatology: {
    Icon: SkinHand,
    fg: "text-orange-600",
    bg: "from-orange-500/20 to-orange-500/5",
    ring: "hover:ring-orange-500/40",
    glow: "hover:shadow-orange-500/20",
    hueName: "orange",
  },
  pathology: {
    Icon: Microscope,
    fg: "text-slate-600",
    bg: "from-slate-400/25 to-slate-400/5",
    ring: "hover:ring-slate-500/40",
    glow: "hover:shadow-slate-500/20",
    hueName: "slate",
  },
  radiology: {
    Icon: ScanFrame,
    fg: "text-blue-500",
    bg: "from-blue-400/25 to-blue-400/5",
    ring: "hover:ring-blue-400/40",
    glow: "hover:shadow-blue-400/20",
    hueName: "blue",
  },
  neurosurgery: {
    Icon: BrainCross,
    fg: "text-violet-600",
    bg: "from-violet-500/20 to-violet-500/5",
    ring: "hover:ring-violet-500/40",
    glow: "hover:shadow-violet-500/20",
    hueName: "violet",
  },
  "plastic-surgery": {
    Icon: FaceSparkle,
    fg: "text-rose-500",
    bg: "from-rose-400/20 to-pink-400/5",
    ring: "hover:ring-rose-400/40",
    glow: "hover:shadow-rose-400/20",
    hueName: "rose",
  },
  rheumatology: {
    Icon: Joint,
    fg: "text-amber-700",
    bg: "from-amber-600/20 to-amber-600/5",
    ring: "hover:ring-amber-600/40",
    glow: "hover:shadow-amber-600/20",
    hueName: "amber",
  },
  urology: {
    Icon: Bladder,
    fg: "text-lime-600",
    bg: "from-lime-500/20 to-lime-500/5",
    ring: "hover:ring-lime-500/40",
    glow: "hover:shadow-lime-500/20",
    hueName: "lime",
  },
  "surgical-gastroenterology": {
    Icon: StomachScalpel,
    fg: "text-green-700",
    bg: "from-green-600/20 to-green-600/5",
    ring: "hover:ring-green-600/40",
    glow: "hover:shadow-green-600/20",
    hueName: "green",
  },
};

// Fallback only used when ``getSpecialtyTheme`` is called with a slug we
// don't yet recognise — in practice this should never fire after the
// importer ran, but it keeps the UI rendering rather than crashing if a
// brand-new specialty is added server-side without a frontend update.
const DEFAULT_THEME: SpecialtyTheme = {
  Icon: Stethoscope,
  fg: "text-blue-600",
  bg: "from-blue-500/20 to-blue-500/5",
  ring: "hover:ring-blue-500/40",
  glow: "hover:shadow-blue-500/20",
  hueName: "blue",
};

/** Slugify "General Medicine" → "general-medicine". Matches the backend's
 *  ``Specialty.slug`` convention so theme lookups by display name "just
 *  work" without callers needing to know the slug. */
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
  /**
   * Disable the ambient (always-on) aura+spin animation layers. The
   * small chips used inside the doctors quick-pick row look cleaner
   * without them; full-size cards on the home / specialties / booking
   * pages keep them on for the futuristic vibe.
   */
  ambient?: boolean;
}

const CHIP_SIZE = {
  sm: { box: "h-10 w-10", icon: "h-5 w-5" },
  md: { box: "h-14 w-14", icon: "h-7 w-7" },
  lg: { box: "h-16 w-16", icon: "h-8 w-8" },
} as const;

/**
 * Squircle chip containing the specialty icon.
 *
 * Visual stack, bottom to top:
 *   1. **Conic-gradient sheen** (``ambient=true``) — slowly spinning
 *      tinted ring behind the icon. Reads as AI/futuristic energy.
 *   2. **Breathing aura** (``ambient=true``) — soft halo that pulses
 *      opacity + scale every 3.6 s so the chip feels alive.
 *   3. **Tinted gradient background** — discipline colour wash.
 *   4. **Inner glow** — slight inset blur that intensifies on hover.
 *   5. **Icon glyph** — anatomically literal so non-readers understand
 *      what discipline the chip represents.
 *
 * All ambient motion is wrapped in ``motion-safe:`` so users who set
 * ``prefers-reduced-motion`` see a calm static chip with no animation.
 */
export function SpecialtyIconChip({
  name,
  size = "md",
  className,
  interactive = true,
  ambient = true,
}: SpecialtyIconChipProps) {
  const theme = getSpecialtyTheme(name);
  const Icon = theme.Icon;
  const sz = CHIP_SIZE[size];

  return (
    <div
      className={cn(
        sz.box,
        "relative rounded-2xl bg-gradient-to-br flex items-center justify-center ring-1 ring-inset overflow-hidden",
        theme.bg,
        // Inner ring colour matches the chip tint (slightly darker boundary)
        "ring-current/10",
        // Hover transform — driven by the parent `group` so multiple icons
        // can sit in a card without each needing its own hover state.
        interactive && "transition-transform duration-300 group-hover:scale-110",
        className,
      )}
    >
      {/* Layer 1 — conic-gradient sheen. The conic-gradient gives an
          AI-ring look; spinning very slowly keeps it sub-perceptual
          but adds a sense that the chip is "online". Sits behind every
          other layer so the icon stays crisp. */}
      {ambient && (
        <div
          aria-hidden
          className={cn(
            "absolute -inset-2 rounded-full opacity-50 mix-blend-screen",
            "[background:conic-gradient(from_0deg,currentColor,transparent_55%,currentColor)]",
            theme.fg,
            "motion-safe:animate-aura-spin",
          )}
        />
      )}

      {/* Layer 2 — breathing aura. A soft tinted halo that pulses every
          3.6 s. Use blur for the watercolour edge; opacity range is
          modest so two adjacent chips don't strobe in sync. */}
      {ambient && (
        <div
          aria-hidden
          className={cn(
            "absolute inset-0.5 rounded-2xl bg-gradient-to-br blur-md",
            theme.bg,
            "motion-safe:animate-aura-pulse",
          )}
        />
      )}

      {/* Layer 3 — static inner glow that brightens on hover. Keeps the
          chip readable in static / reduced-motion mode where layer 1+2
          are suppressed. */}
      <div
        aria-hidden
        className={cn(
          "absolute inset-1 rounded-xl bg-gradient-to-br opacity-40 blur-sm transition-opacity duration-500 group-hover:opacity-90",
          theme.bg,
        )}
      />

      {/* Layer 4 — the icon. Always on top, never blurred. The
          group-hover scale gives a satisfying "the chip notices you"
          response when the parent card is hovered. */}
      <Icon
        className={cn(
          sz.icon,
          theme.fg,
          "relative z-10 drop-shadow-sm",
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
