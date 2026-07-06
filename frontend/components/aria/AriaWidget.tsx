"use client";

/**
 * AriaWidget — floating action button + slide-up chat panel.
 *
 * Visual design (matches the home-page hero):
 *   • Mesh-gradient backdrop with three drifting cyan / indigo / violet
 *     blurred blobs.
 *   • This outer panel is Aria's ONE glass layer (`backdrop-blur-xl`) —
 *     Phase 4 "Tile" redesign consolidated every inner band (header, chip
 *     row, input bar, message bubbles) down to solid/near-solid surfaces
 *     that no longer carry their own blur, which is what stacked-glass-
 *     panes anti-pattern criticism (see Apple's own Liquid Glass launch)
 *     is about. `useReducedGlass()` swaps this layer to fully solid for
 *     low-end devices / slow connections.
 *   • Subtle grid pattern with radial mask for depth.
 *
 * Sizing — narrow vertical column with a 2:1 height-to-width ratio so
 * the panel sits unobtrusively along the right edge without blocking
 * the page's sticky top navigation:
 *   • Desktop : 320 × 640 px target, capped at `100vh − 13 rem` so
 *               the sticky emergency banner + navbar (~9 rem combined)
 *               stays uncovered. Anchored bottom-right (`bottom-20`).
 *   • Mobile  : Full-width bottom sheet, 55vh target, capped at
 *               `100vh − 9 rem` so the patient portal `PatientHeader`
 *               (or the public navbar + emergency cluster) stays
 *               visible + tappable above the sheet.
 *
 * Visibility persists in sessionStorage (not localStorage) so reopening
 * the chat across page navigations feels stateful without violating the
 * DPDP "session-only" promise.
 */

import { useEffect, useState } from "react";
import { X, Sparkles } from "lucide-react";

import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { useReducedGlass } from "@/lib/hooks/useReducedGlass";
import { cn } from "@/lib/utils";

import { AriaChat } from "./AriaChat";
import { AriaIcon, AriaIconButton } from "./AriaIcon";

const OPEN_KEY = "aria_widget_open";
// Marks the per-session flag we use to stop replaying the entrance / greeting
// animations every time the FAB re-mounts during client-side navigation.
const SEEN_KEY = "aria_widget_seen";

export function AriaWidget() {
  const { t } = useI18n();
  // Legacy store flag is still respected — any call to `setAriaOpen(true)`
  // (e.g. the hero CTA) keeps working.
  const storeOpen = useAppStore((s) => s.isAriaOpen);
  const setStoreOpen = useAppStore((s) => s.setAriaOpen);
  const [hydrated, setHydrated] = useState(false);
  // Phase 4 — solid-surface fallback for low-end devices / slow connections
  // (manual toggle, auto-seeded once from connection quality). Only the
  // OUTER panel's own translucency responds to this — see the "Tile"
  // redesign note below on why nothing else in the tree gets its own blur.
  const [reducedGlass] = useReducedGlass();

  // ── First-visit attention state ──────────────────────────────────────
  // ``isFirstVisit`` drives the entrance bounce + the floating greeting
  // tag. Stored in sessionStorage so a user navigating between pages
  // doesn't see the greeting repeatedly; it resets when the tab closes.
  const [isFirstVisit, setIsFirstVisit] = useState(false);
  const [showGreetingTag, setShowGreetingTag] = useState(false);
  // ``attentionTick`` toggles every ~9s while the chat is closed to drive
  // the periodic "wave + ping" attention animation on the FAB.
  const [attentionTick, setAttentionTick] = useState(0);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const saved = window.sessionStorage.getItem(OPEN_KEY);
    if (saved === "1") setStoreOpen(true);
    const seen = window.sessionStorage.getItem(SEEN_KEY);
    if (!seen) {
      setIsFirstVisit(true);
      setShowGreetingTag(true);
      window.sessionStorage.setItem(SEEN_KEY, "1");
      // Greeting tag fades out after ~6 s so it doesn't linger forever.
      const tagTimer = window.setTimeout(() => setShowGreetingTag(false), 6000);
      // Clear `isFirstVisit` after entrance animation finishes so subsequent
      // re-renders don't keep slamming the bounce keyframes.
      const entranceTimer = window.setTimeout(() => setIsFirstVisit(false), 1400);
      setHydrated(true);
      return () => {
        window.clearTimeout(tagTimer);
        window.clearTimeout(entranceTimer);
      };
    }
    setHydrated(true);
  }, [setStoreOpen]);

  // Periodic attention pulse — toggles a CSS class so the FAB plays the
  // wave + ping animation. Skipped while the panel is open (no point
  // grabbing attention for something the user is already using).
  useEffect(() => {
    if (storeOpen) return;
    const interval = window.setInterval(() => {
      setAttentionTick((n) => n + 1);
    }, 9000);
    return () => window.clearInterval(interval);
  }, [storeOpen]);

  useEffect(() => {
    if (!hydrated || typeof window === "undefined") return;
    if (storeOpen) window.sessionStorage.setItem(OPEN_KEY, "1");
    else           window.sessionStorage.removeItem(OPEN_KEY);
  }, [storeOpen, hydrated]);

  // Hide the greeting tag the moment the user actually opens the chat.
  useEffect(() => {
    if (storeOpen) setShowGreetingTag(false);
  }, [storeOpen]);

  const greeting = t.aria.greeting;

  return (
    <>
      {/* ── Slide-up drawer / side panel ──────────────────────────────── */}
      <div
        className={cn(
          "fixed z-50 transition-all duration-300 ease-out",
          // Mobile : full-width bottom sheet. Desktop : tall side panel.
          "bottom-0 right-0 left-0 sm:left-auto sm:bottom-20 sm:right-4",
          // M19.2 — bumped desktop width from 240 → 320 px so the voice
          // booking panel's slot summary doesn't truncate doctor names
          // or dates. Still narrow enough to live next to a page
          // without dominating it, but readable.
          "sm:w-[320px] sm:max-w-[calc(100vw-2rem)]",
          // M19.3 / M19.4 — Top-of-screen clearance fix.
          //
          // The panel anchors at `bottom-0` (mobile) / `bottom-20` (desktop)
          // and grows UPWARD. The cap value needs to subtract BOTH the
          // bottom-anchor offset AND the height of the sticky top nav
          // (emergency banner ~28 px + navbar ~56 px + safety margin =
          // ~10 rem total). Using `100vh − 6 rem` (the original M19.2
          // value) left only 16 px above the panel — the chat header
          // covered the language toggle + patient login button at the
          // top of the page.
          //
          // New rules: mobile bottom sheet stops 9 rem (~144 px) shy of
          // the top; desktop side panel stops 13 rem (~208 px) shy of
          // the top — leaves clear space above for both the sticky nav
          // and a comfortable visual gap.
          "h-[65vh] max-h-[calc(100vh-9rem)] sm:h-[640px] sm:max-h-[calc(100vh-13rem)]",
          "rounded-t-3xl sm:rounded-3xl",
          // Phase 4 "Tile" redesign — this is the panel's ONE primary glass
          // layer (translucent + `backdrop-blur-xl` so the mesh-gradient
          // underneath shows through). Every other band inside the panel
          // (header, chip row, input bar, message bubbles) used to carry
          // its OWN `backdrop-blur-*` too — stacked glass panes are exactly
          // what made Apple's own Liquid Glass launch read as muddy/low-
          // contrast. Those inner bands are now solid or near-solid instead
          // (see `AriaChat.tsx` / `AriaBubble.tsx`), so this is the only
          // surface actually blurring the backdrop.
          //
          // `reducedGlass` swaps this to a fully solid surface for
          // low-end devices / slow connections — same border/shadow, no
          // translucency or blur cost at all.
          reducedGlass
            ? "bg-white dark:bg-slate-900"
            : "bg-white/85 dark:bg-slate-900/85 backdrop-blur-xl",
          "border border-cyan-200/40 dark:border-cyan-800/30",
          "shadow-[0_20px_60px_-15px_rgba(34,211,238,0.35)]",
          "overflow-hidden flex flex-col",
          storeOpen
            ? "opacity-100 translate-y-0 pointer-events-auto scale-100"
            : "opacity-0 translate-y-6 pointer-events-none scale-95",
        )}
        aria-hidden={!storeOpen}
        role="dialog"
        aria-label="Aria AI assistant"
      >
        {/* ── Mesh-gradient backdrop (same recipe as home hero) ───────
            Skipped entirely under `reducedGlass` — with a solid panel on
            top these blurred, animated blobs are invisible anyway, so
            rendering them would just burn GPU for nothing on the low-end
            devices this mode exists for. */}
        {!reducedGlass && (
          <div aria-hidden className="absolute inset-0 -z-10 overflow-hidden rounded-3xl">
            <div className="absolute -top-16 -left-16 h-56 w-56 rounded-full bg-cyan-400/35 blur-3xl motion-safe:animate-blob" />
            <div
              className="absolute top-1/3 -right-20 h-60 w-60 rounded-full bg-indigo-500/30 blur-3xl motion-safe:animate-blob"
              style={{ animationDelay: "-7s" }}
            />
            <div
              className="absolute bottom-0 left-1/4 h-48 w-48 rounded-full bg-violet-500/30 blur-3xl motion-safe:animate-blob"
              style={{ animationDelay: "-13s" }}
            />
            {/* Subtle grid pattern with radial mask */}
            <div
              className="absolute inset-0 opacity-[0.05] dark:opacity-[0.07] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:24px_24px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)]"
            />
          </div>
        )}

        {/* ── Header — compact for the narrow panel ──────────────────── */}
        {/* Phase 4 — dropped `backdrop-blur-md`: at 95% gradient opacity
            the blur was doing nothing visible except being a second
            stacked glass layer on top of the panel's own blur. */}
        <div className="flex items-center justify-between gap-1.5 px-2 py-1.5 bg-gradient-to-r from-cyan-500/95 via-blue-600/95 to-violet-600/95 text-white shrink-0">
          <div className="flex items-center gap-1.5 min-w-0">
            <div className="rounded-full bg-white/20 p-0.5 ring-1 ring-white/30 shrink-0">
              <AriaIcon state="idle" size="xs" />
            </div>
            <div className="min-w-0 leading-tight">
              <p className="font-bold text-[11px]">{t.aria.title}</p>
              <p className="text-[9px] text-white/85 truncate">{t.aria.subtitle}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setStoreOpen(false)}
            aria-label={t.common.close}
            className="h-5 w-5 inline-flex items-center justify-center rounded-full hover:bg-white/25 transition-colors shrink-0"
          >
            <X className="h-3 w-3" aria-hidden />
          </button>
        </div>

        {/* ── Chat body ─────────────────────────────────────────────── */}
        <div className="flex-1 min-h-0 relative">
          {hydrated && storeOpen && <AriaChat greeting={greeting} />}
        </div>
      </div>

      {/* ── Floating action button (always visible). ``md`` avatar keeps
            the button compact while still tappable on mobile. Wraps the
            button in an attention-grabbing animation rig built from the
            Tailwind keyframes registered in ``tailwind.config.ts``. ──── */}
      <div
        className={cn(
          "fixed bottom-4 right-4 z-50 transition-all duration-300",
          storeOpen ? "scale-75 opacity-40 pointer-events-none" : "scale-100 opacity-100",
          // Entrance bounce — applied once per session on first visit.
          isFirstVisit && "motion-safe:animate-aria-fab-entrance",
        )}
      >
        {/* Concentric "ping" ring that emanates outward each attention
            tick. The ``key`` re-mounts the span on every tick so the
            keyframe replays — Tailwind animations are one-shot here. */}
        <span
          key={`ping-${attentionTick}`}
          aria-hidden
          className="absolute inset-0 rounded-full bg-cyan-400/35 motion-safe:animate-aria-fab-ping pointer-events-none -z-10"
        />
        {/* Sparkle accent — small amber twinkle on every attention tick. */}
        <span
          key={`sparkle-${attentionTick}`}
          aria-hidden
          className="absolute -top-1 -left-1 text-amber-400 motion-safe:animate-aria-fab-sparkle pointer-events-none"
          style={{ filter: "drop-shadow(0 0 4px rgba(250, 204, 21, 0.8))" }}
        >
          <Sparkles className="h-3 w-3" />
        </span>

        {/* Greeting tag — small "Hi! Ask me anything" chip that hovers
            next to the FAB on first visit, fades out after 6 s. */}
        {showGreetingTag && (
          <div
            className="absolute right-full mr-3 top-1/2 -translate-y-1/2 whitespace-nowrap motion-safe:animate-aria-fab-greet-in"
            role="status"
          >
            <button
              type="button"
              onClick={() => setStoreOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white dark:bg-slate-900 text-foreground shadow-lg border border-cyan-300/50 text-[11px] font-semibold hover:bg-cyan-50 transition-colors"
            >
              <span className="text-cyan-600">👋</span>
              {t.aria.greetingTagText ?? "Hi! Ask me anything"}
            </button>
            {/* Speech-bubble tail */}
            <span
              aria-hidden
              className="absolute top-1/2 -right-1.5 -translate-y-1/2 w-0 h-0 border-y-[6px] border-y-transparent border-l-[7px] border-l-white dark:border-l-slate-900"
            />
          </div>
        )}

        {/* The actual FAB — wrapped so the wave animation rotates only
            the button, not the ping / sparkle / greeting layers. */}
        <span
          key={`wave-${attentionTick}`}
          aria-hidden
          className="inline-block origin-[70%_90%] motion-safe:animate-aria-fab-wave"
        >
          <AriaIconButton
            state="idle"
            size="md"
            onClick={() => setStoreOpen(!storeOpen)}
            ariaLabel={storeOpen ? t.common.close : t.aria.title}
          />
        </span>
      </div>
    </>
  );
}
