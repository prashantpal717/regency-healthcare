"use client";

/**
 * AriaIcon — Aria's avatar portrait + animated state ring.
 *
 * The character itself is a static rendered illustration loaded from
 * ``/public/aria-avatar.png`` (futuristic AI nurse with Bluetooth
 * earpiece and white medical uniform). The component layers four
 * animation effects *around* the image so the avatar still reads as
 * "alive" without us having to rig the underlying art:
 *
 *   1. Halo glow            — soft cyan/violet radial gradient behind.
 *   2. State ring           — cyan ring stroke around the avatar that
 *                             pulses (listening) or stays calm (idle).
 *   3. Speaking ripples     — two concentric cyan rings emanating outward.
 *   4. Thinking dots        — three violet dots float above the avatar.
 *
 * State table (set via ``data-state`` on the wrapper):
 *   idle      — gentle breathing scale + slow halo pulse
 *   listening — state ring pulses fast (~0.8 s)
 *   speaking  — concentric ripples emanate continuously
 *   thinking  — violet dots float above the avatar
 *   static    — all animation paused (used for dense lists)
 *
 * Sizes (after the May-2026 shrink — see the size table in this file)
 * are the single source of truth; consumers pass ``size="sm"`` etc.
 * rather than raw pixels.
 */

import { cn } from "@/lib/utils";

export type AriaState = "idle" | "listening" | "speaking" | "thinking";

export interface AriaIconProps {
  state?: AriaState;
  size?: "xs" | "sm" | "md" | "lg" | "xl";
  className?: string;
  /** Disable all animation — e.g. inside historical chat bubbles. */
  static?: boolean;
}

// Reduced from the previous SVG-character sizes — the new portrait reads
// well at smaller dimensions because it has crisper rendering than the
// hand-drawn SVG it replaced. xs is now 20 px (was 24), xl is 72 px (was 88).
const SIZE_PX: Record<NonNullable<AriaIconProps["size"]>, number> = {
  xs: 20,
  sm: 26,
  md: 36,
  lg: 52,
  xl: 72,
};

const AVATAR_SRC = "/aria-avatar.png";

export function AriaIcon({
  state = "idle",
  size = "md",
  className,
  static: isStatic = false,
}: AriaIconProps) {
  const px = SIZE_PX[size];

  return (
    <span
      data-state={isStatic ? "static" : state}
      className={cn("aria-icon-root inline-flex relative shrink-0", className)}
      style={{ width: px, height: px }}
      aria-hidden
    >
      {/* ── Halo glow (background) ─────────────────────────────────── */}
      <span className="aria-halo" />

      {/* ── Speaking ripples ───────────────────────────────────────── */}
      <span className="aria-ripple aria-ripple-1" />
      <span className="aria-ripple aria-ripple-2" />

      {/* ── State ring (cyan stroke around avatar) ─────────────────── */}
      <span className="aria-state-ring" />

      {/* ── Avatar portrait ────────────────────────────────────────── */}
      <span className="aria-portrait">
        {/* Plain <img> not <Image>: we want full control of animation
            transforms without next/image's wrapping div + layout shifts. */}
        <img
          src={AVATAR_SRC}
          alt=""
          width={px}
          height={px}
          draggable={false}
          loading={size === "xs" || size === "sm" ? "lazy" : "eager"}
        />
      </span>

      {/* ── Thinking dots (only visible in "thinking") ─────────────── */}
      <span className="aria-thinking" aria-hidden>
        <span className="aria-dot aria-dot-1" />
        <span className="aria-dot aria-dot-2" />
        <span className="aria-dot aria-dot-3" />
      </span>

      <style jsx>{`
        .aria-icon-root {
          --halo-dur: 4.5s;
          --ring-dur: 3s;
          --breath-dur: 4.5s;
          isolation: isolate; /* contain z-index stack within the component */
        }
        .aria-icon-root[data-state="listening"] { --ring-dur: 0.8s; --halo-dur: 2s; }
        .aria-icon-root[data-state="thinking"]  { --halo-dur: 3s; }
        .aria-icon-root[data-state="speaking"]  { --ring-dur: 1.4s; }
        .aria-icon-root[data-state="static"]    { --halo-dur: 0s; --ring-dur: 0s; --breath-dur: 0s; }

        /* ── Halo ───────────────────────────────────────────────────── */
        .aria-halo {
          position: absolute; inset: -12%;
          background: radial-gradient(
            closest-side,
            rgba(125, 249, 255, 0.55) 0%,
            rgba(99, 102, 241, 0.30) 55%,
            rgba(123, 47, 190, 0) 100%
          );
          border-radius: 9999px;
          filter: blur(2px);
          z-index: 0;
          animation: aria-halo var(--halo-dur) ease-in-out infinite;
        }
        @keyframes aria-halo {
          0%, 100% { opacity: 0.55; transform: scale(1); }
          50%      { opacity: 0.95; transform: scale(1.08); }
        }

        /* ── State ring ─────────────────────────────────────────────── */
        .aria-state-ring {
          position: absolute; inset: -3%;
          border-radius: 9999px;
          box-shadow: 0 0 0 1.5px rgba(34, 211, 238, 0.7);
          z-index: 2;
          opacity: 0.7;
          animation: aria-ring var(--ring-dur) ease-in-out infinite;
        }
        @keyframes aria-ring {
          0%, 100% { box-shadow: 0 0 0 1.5px rgba(34, 211, 238, 0.55), 0 0 6px 1px rgba(34, 211, 238, 0.20); }
          50%      { box-shadow: 0 0 0 2px   rgba(34, 211, 238, 0.95), 0 0 14px 2px rgba(34, 211, 238, 0.55); }
        }
        .aria-icon-root[data-state="listening"] .aria-state-ring {
          box-shadow: 0 0 0 2px rgba(244, 63, 94, 0.85);
        }
        .aria-icon-root[data-state="listening"] .aria-state-ring {
          animation-name: aria-ring-listen;
        }
        @keyframes aria-ring-listen {
          0%, 100% { box-shadow: 0 0 0 1.5px rgba(244, 63, 94, 0.55), 0 0 6px 1px rgba(244, 63, 94, 0.30); }
          50%      { box-shadow: 0 0 0 3px   rgba(244, 63, 94, 1.00), 0 0 18px 3px rgba(244, 63, 94, 0.70); }
        }

        /* ── Portrait ───────────────────────────────────────────────── */
        .aria-portrait {
          position: relative; z-index: 3;
          width: 100%; height: 100%;
          border-radius: 9999px;
          overflow: hidden;
          background: linear-gradient(135deg, #cffafe 0%, #ede9fe 100%);
          box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.6);
          animation: aria-breath var(--breath-dur) ease-in-out infinite;
        }
        .aria-portrait :global(img) {
          width: 100%; height: 100%;
          object-fit: cover;
          object-position: center 25%; /* favour face / shoulders over hands */
          user-select: none;
          -webkit-user-drag: none;
          display: block;
        }
        @keyframes aria-breath {
          0%, 100% { transform: scale(1)    translateY(0); }
          50%      { transform: scale(1.03) translateY(-0.5px); }
        }

        /* ── Speaking ripples ───────────────────────────────────────── */
        .aria-ripple {
          position: absolute; inset: 0;
          border-radius: 9999px;
          border: 1.5px solid rgba(34, 211, 238, 0.7);
          opacity: 0;
          z-index: 1;
          pointer-events: none;
        }
        @keyframes aria-ripple-out {
          0%   { opacity: 0.7; transform: scale(0.9); }
          100% { opacity: 0;   transform: scale(1.7); }
        }
        .aria-icon-root[data-state="speaking"] .aria-ripple-1 { animation: aria-ripple-out 1.6s ease-out infinite; }
        .aria-icon-root[data-state="speaking"] .aria-ripple-2 { animation: aria-ripple-out 1.6s ease-out infinite; animation-delay: 0.7s; }

        /* ── Thinking dots ──────────────────────────────────────────── */
        .aria-thinking {
          position: absolute;
          top: -28%; right: -10%;
          display: flex; gap: 2px;
          z-index: 4;
          pointer-events: none;
        }
        .aria-dot {
          width: 4px; height: 4px;
          border-radius: 9999px;
          background: #7B2FBE;
          opacity: 0;
        }
        @keyframes aria-dot {
          0%, 100% { opacity: 0; transform: translateY(0); }
          50%      { opacity: 1; transform: translateY(-2px); }
        }
        .aria-icon-root[data-state="thinking"] .aria-dot-1 { animation: aria-dot 1.2s ease-in-out infinite; }
        .aria-icon-root[data-state="thinking"] .aria-dot-2 { animation: aria-dot 1.2s ease-in-out infinite; animation-delay: 0.2s; }
        .aria-icon-root[data-state="thinking"] .aria-dot-3 { animation: aria-dot 1.2s ease-in-out infinite; animation-delay: 0.4s; }

        @media (prefers-reduced-motion: reduce) {
          .aria-halo, .aria-state-ring, .aria-portrait,
          .aria-ripple, .aria-dot { animation: none !important; }
        }
      `}</style>
    </span>
  );
}

/**
 * AriaIconButton — circular gradient-ringed FAB wrapping the avatar.
 * Used on every public page so visitors can reach Aria with one tap.
 */
export function AriaIconButton({
  state = "idle",
  size = "lg",
  onClick,
  ariaLabel,
}: {
  state?: AriaState;
  size?: AriaIconProps["size"];
  onClick: () => void;
  ariaLabel: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={ariaLabel}
      className={cn(
        "group relative inline-flex items-center justify-center rounded-full",
        "bg-gradient-to-br from-cyan-400 via-blue-500 to-violet-600",
        "shadow-[0_8px_30px_-6px_rgba(34,211,238,0.55)]",
        "ring-2 ring-white/50 ring-offset-2 ring-offset-transparent",
        "transition-all duration-300 hover:scale-[1.06] active:scale-95",
        "focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-cyan-300/70",
      )}
      style={{ padding: 4 }}
    >
      {/* Outer breathing halo — soft so the avatar inside stays the focus */}
      <span
        aria-hidden
        className="absolute inset-0 rounded-full bg-cyan-400/40 blur-2xl opacity-60 group-hover:opacity-90 motion-safe:animate-pulse"
      />
      <span className="relative">
        <AriaIcon state={state} size={size} />
      </span>
    </button>
  );
}
