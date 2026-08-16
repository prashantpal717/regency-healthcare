"use client";

/**
 * Marketing home page.
 *
 * Sections (top → bottom):
 *   1. Hero          — mesh-gradient backdrop, primary + secondary CTA, trust strip.
 *   2. Stats         — six headline numbers across NABH/doctors/cities.
 *   3. Why Saral   — four feature cards explaining the platform's promise.
 *   4. Specialties   — coloured icon-card grid (data from /api/specialties).
 *   5. Hospitals     — three facility cards with imagery (data from /api/hospitals).
 *   6. Aria teaser   — gradient call-out for the AI symptom assistant.
 *   7. Final CTA     — closing booking / portal-sign-in pitch.
 *
 * Motion choices
 * --------------
 * All motion is pure CSS — no framer-motion. We rely on `tailwindcss-animate`
 * for entrance animations (`animate-in fade-in slide-in-from-bottom-X`) and on
 * three custom keyframes defined in `tailwind.config.ts`:
 *
 *   - `animate-blob`           — three slow-drifting gradient orbs in the hero.
 *   - `animate-gradient-shift` — animates background-position for brand bands.
 *   - `animate-float`          — gentle vertical bob for highlight chips.
 *
 * The motion respects `prefers-reduced-motion` automatically because the
 * `tailwindcss-animate` plugin already gates its utilities on the media query;
 * the custom keyframes degrade to a static frame when reduced motion is on.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bot, Calendar, ChevronRight, MapPin, Phone, Shield, Stethoscope,
  Users, Building2, Clock, Sparkles, Activity, FileHeart, Siren,
  ArrowRight, BadgeCheck, Star, Check, Bed, HeartPulse, Brain, Bone,
  MessageCircle, SendHorizonal, UsersRound, Atom, Award, Microscope,
  Ambulance, Droplets, Trophy,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import {
  specialtiesApi, hospitalsApi, type Specialty, type HospitalSummary,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  SpecialtyIconChip, getSpecialtyTheme,
} from "@/components/specialty/SpecialtyIcon";
import { AriaIcon } from "@/components/aria/AriaIcon";
import { cn } from "@/lib/utils";

/**
 * Stat tile definitions.
 *
 * `target` drives the count-up animation; non-numeric stats (e.g. the NABH
 * "✓") use `target: null` to skip the count and play a stamp animation
 * instead. `suffix` is appended verbatim once the count completes — used
 * for "+" markers without affecting the easing.
 */
// Verified stats per institutional registry REG-RAW-DATA-2026-V1. The
// previous numbers (50+ doctors, 3 facilities, 25 years) were marketing
// placeholders from the MVP build; these reflect the real operational
// scale and have been signed off by corporate.
const STATS = [
  { icon: Users,       target: 240,    suffix: "+", labelKey: "doctors"    as const },
  { icon: Building2,   target: 7,      suffix: "",  labelKey: "facilities" as const },
  { icon: Bed,         target: 1000,   suffix: "+", labelKey: "beds"       as const },
  { icon: HeartPulse,  target: 100000, suffix: "+", labelKey: "surgeries"  as const },
  { icon: Clock,       target: 30,     suffix: "+", labelKey: "trust"      as const },
  // NABH+NABL tile replaced May 2026 with the verified workforce footprint
  // — the trust signal moved into the Centers of Excellence accreditation
  // strip, freeing this slot for a number that better matches the rest of
  // the row (all the other tiles count up; the NABH tile just rendered a ✓).
  { icon: UsersRound, target: 4000,   suffix: "+", labelKey: "staff"      as const },
] as const;

const WHY_ITEMS = [
  { icon: Bot,        key: "aiTriage"  as const, tint: "from-blue-500/15 to-blue-500/0",       fg: "text-blue-600"   },
  { icon: Calendar,   key: "sameDay"   as const, tint: "from-emerald-500/15 to-emerald-500/0", fg: "text-emerald-600" },
  { icon: FileHeart,  key: "records"   as const, tint: "from-purple-500/15 to-purple-500/0",   fg: "text-purple-600"  },
  { icon: Siren,      key: "emergency" as const, tint: "from-rose-500/15 to-rose-500/0",       fg: "text-rose-600"    },
];

// ── Hero ─────────────────────────────────────────────────────────────────────
function HeroSection() {
  const { t, isHindi } = useI18n();
  const setAriaOpen = useAppStore((s) => s.setAriaOpen);
  // Primary "Book Appointment" CTA links to the public doctor directory
  // so the visitor picks a doctor first and books an on-page slot.
  // Intentionally NOT through Aria — Aria is a separate chatbot service
  // and routing the formal booking flow through it conflates two
  // different DPDP consents.

  const titleLines = t.home.hero.title.split("\n");

  return (
    <section className="relative overflow-hidden">
      {/* Mesh-gradient backdrop. Three blurred blobs drift independently
          for an organic, brand-coloured background that never repeats. */}
      <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-blue-50/30 to-background dark:via-blue-950/20" />
      <div aria-hidden className="absolute -top-24 -left-16 h-[36rem] w-[36rem] rounded-full bg-blue-500/20 blur-3xl animate-blob" />
      <div aria-hidden className="absolute top-1/3 -right-24 h-[34rem] w-[34rem] rounded-full bg-cyan-400/20 blur-3xl animate-blob" style={{ animationDelay: "-6s" }} />
      <div aria-hidden className="absolute bottom-0 left-1/3 h-[28rem] w-[28rem] rounded-full bg-indigo-500/15 blur-3xl animate-blob" style={{ animationDelay: "-12s" }} />
      {/* Subtle grid pattern for depth */}
      <div
        aria-hidden
        className="absolute inset-0 -z-10 opacity-[0.04] dark:opacity-[0.06] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)]"
      />

      {/* Top padding tightened May 2026 — the sticky cluster (emergency
          banner + navbar) takes up ~96px on its own, so the old `pt-32`
          on desktop was stacking with that to leave a huge empty band
          below the navbar before the eyebrow chip even appeared. */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-3 sm:pt-2 lg:pt-6 pb-16 sm:pb-24 relative">
        <div className="max-w-3xl">
          {/* Eyebrow chip */}
          <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/20 bg-blue-500/5 backdrop-blur-sm px-3 py-1 text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-700 dark:text-blue-300 animate-in fade-in slide-in-from-bottom-2 duration-700">
            <BadgeCheck className="h-3.5 w-3.5" aria-hidden />
            {t.home.hero.eyebrow}
          </div>

          {/* Headline */}
          <h1
            className={cn(
              "mt-6 text-balance font-bold tracking-tight leading-[1.05] text-foreground animate-in fade-in slide-in-from-bottom-3 duration-700",
              "text-[2.6rem] sm:text-6xl lg:text-7xl",
              isHindi && "font-hindi"
            )}
            style={{ animationDelay: "80ms" }}
          >
            <span className="block">{titleLines[0] ?? t.home.hero.title}</span>
            {titleLines[1] && (
              <span
                className="block bg-clip-text text-transparent bg-gradient-to-r from-blue-600 via-blue-500 to-cyan-500 bg-[length:200%_auto] animate-gradient-shift"
              >
                {titleLines[1]}
              </span>
            )}
          </h1>

          {/* Subtitle */}
          <p
            className={cn(
              "mt-6 max-w-2xl text-pretty text-base sm:text-lg lg:text-xl text-muted-foreground leading-relaxed animate-in fade-in slide-in-from-bottom-4 duration-700",
              isHindi && "font-hindi"
            )}
            style={{ animationDelay: "160ms" }}
          >
            {t.home.hero.subtitle}
          </p>

          {/* CTAs */}
          <div
            className="mt-8 flex flex-wrap items-center gap-3 animate-in fade-in slide-in-from-bottom-5 duration-700"
            style={{ animationDelay: "240ms" }}
          >
            <Button
              size="lg"
              asChild
              className="h-12 px-6 text-base shadow-lg shadow-blue-500/20 hover:shadow-blue-500/30 transition-shadow"
            >
              <Link href="/doctors">
                <Calendar className="h-5 w-5 mr-2" aria-hidden />
                {t.home.hero.cta}
              </Link>
            </Button>
            <Button
              size="lg"
              variant="outline"
              className="h-12 px-6 text-base bg-white/60 dark:bg-white/5 backdrop-blur border-blue-500/20 hover:bg-white/80 hover:border-blue-500/40"
              onClick={() => setAriaOpen(true)}
            >
              <Sparkles className="h-5 w-5 mr-2 text-blue-600" aria-hidden />
              {t.home.hero.secondaryCta}
            </Button>
          </div>

          {/* Trust strip + emergency chip */}
          <div
            className="mt-10 flex flex-wrap items-center gap-x-6 gap-y-3 text-sm text-muted-foreground animate-in fade-in duration-700"
            style={{ animationDelay: "320ms" }}
          >
            <span className="flex items-center gap-1.5">
              <span className="relative flex h-2.5 w-2.5">
                <span className="absolute inline-flex h-full w-full rounded-full bg-red-500/60 animate-ping" />
                <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-red-500" />
              </span>
              <span className="font-medium text-foreground">{t.home.hero.emergency}</span>
              <span className="hidden sm:inline">·</span>
            </span>
            <span className="flex items-center gap-1.5">
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
              <span className="ml-0.5">{t.home.hero.trustLine}</span>
            </span>
          </div>
        </div>

        {/* Floating "Aria" preview card — visible from lg+. Click anywhere
            on the card to open the real Aria panel. Now uses the AI-girl
            avatar (matches the rest of the Aria UI) and demos the actual
            doctor-lookup capability — including real doctor names returned
            by the structured backend query so visitors see the live data
            shape, not a vague triage hint. */}
        <button
          type="button"
          onClick={() => setAriaOpen(true)}
          aria-label={t.home.hero.secondaryCta}
          className="hidden lg:flex flex-col text-left absolute right-8 top-14 w-80 rounded-2xl border border-cyan-300/40 bg-white/85 dark:bg-slate-900/80 backdrop-blur-xl p-3 shadow-2xl shadow-cyan-500/15 motion-safe:animate-float hover:-translate-y-1 hover:shadow-cyan-500/25 transition-all duration-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500/50"
        >
          {/* Header — avatar + identity + live dot */}
          <div className="flex items-center gap-2.5">
            <div className="shrink-0">
              <AriaIcon state="speaking" size="md" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-bold flex items-center gap-1.5">
                Aria
                <span className="text-[9px] font-semibold tracking-wider uppercase text-cyan-700 bg-cyan-500/10 px-1.5 py-0.5 rounded-full ring-1 ring-cyan-500/20">
                  AI Assistant
                </span>
              </p>
              <p className="text-[10px] text-muted-foreground flex items-center gap-1.5">
                <span className="relative flex h-1.5 w-1.5">
                  <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-400 motion-safe:animate-ping opacity-75" />
                  <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-500" />
                </span>
                Online · responds in seconds
              </p>
            </div>
          </div>

          {/* User bubble — example query */}
          <div className="mt-2.5 self-end max-w-[85%] rounded-2xl rounded-br-md bg-gradient-to-br from-cyan-500 to-violet-600 text-white px-3 py-1.5 text-[11px] leading-snug shadow-sm">
            Find a cardiologist in Kanpur
          </div>

          {/* Aria response bubble — live doctor list (mirrors what the
              real /api/aria/chat returns from the doctor_lookup module) */}
          <div className="mt-1.5 self-start max-w-[92%] rounded-2xl rounded-bl-md bg-white dark:bg-slate-800 border border-cyan-200/50 dark:border-cyan-800/40 px-3 py-2 text-[11px] leading-snug shadow-sm space-y-1.5">
            <span className="inline-flex items-center gap-1 text-[9px] font-bold uppercase tracking-wider text-rose-700 bg-rose-500/10 ring-1 ring-rose-500/20 px-1.5 py-0.5 rounded-full">
              <HeartPulse className="h-2.5 w-2.5" aria-hidden />
              Cardiology · Kanpur
            </span>
            <div className="space-y-0.5 text-foreground/85">
              <p className="flex items-center justify-between gap-2">
                <span className="font-semibold truncate">Dr. Deepak Pandey</span>
                <span className="flex items-center gap-0.5 text-amber-600 shrink-0">
                  <Star className="h-2.5 w-2.5 fill-current" aria-hidden /> 4.9
                </span>
              </p>
              <p className="flex items-center justify-between gap-2">
                <span className="font-semibold truncate">Dr. Vijay Reddy</span>
                <span className="flex items-center gap-0.5 text-amber-600 shrink-0">
                  <Star className="h-2.5 w-2.5 fill-current" aria-hidden /> 4.8
                </span>
              </p>
              <p className="flex items-center justify-between gap-2">
                <span className="font-semibold truncate">Dr. Nisha Patel</span>
                <span className="flex items-center gap-0.5 text-amber-600 shrink-0">
                  <Star className="h-2.5 w-2.5 fill-current" aria-hidden /> 4.6
                </span>
              </p>
            </div>
          </div>

          {/* Footer — capability chips */}
          <div className="mt-2 flex flex-wrap gap-1">
            {[
              { icon: Calendar,       label: "Book in chat" },
              { icon: Sparkles,       label: "Hindi + EN" },
              { icon: MessageCircle,  label: "Voice & listen" },
            ].map(({ icon: ChipIcon, label }) => (
              <span
                key={label}
                className="inline-flex items-center gap-1 rounded-full bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 ring-1 ring-cyan-500/20 px-1.5 py-0.5 text-[9px] font-semibold"
              >
                <ChipIcon className="h-2 w-2" aria-hidden />
                {label}
              </span>
            ))}
          </div>
        </button>
      </div>
    </section>
  );
}

// ── Animation hooks (local — used only by StatsSection) ─────────────────────

/**
 * Fire `true` once when the referenced element scrolls into view.
 *
 * One-shot by design: the stats animate exactly once per page load so a
 * user scrolling up and down doesn't see them re-tween. Threshold defaults
 * to 0.3 so the count only starts when roughly a third of the bar is on
 * screen — avoids "wasted" animations during fast scrolls past.
 */
function useInViewOnce<T extends Element>(
  // React 19 types `useRef<T>(null)` as `RefObject<T | null>`; the body
  // already guards on `ref.current` being null.
  ref: React.RefObject<T | null>,
  threshold = 0.3,
) {
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node || inView) return;
    if (typeof IntersectionObserver === "undefined") {
      // SSR / very old browsers — fall back to "visible now".
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setInView(true);
          observer.disconnect();
        }
      },
      { threshold },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [ref, threshold, inView]);
  return inView;
}

/**
 * Tween an integer from 0 → `target` over `duration` ms using ease-out cubic.
 *
 * - `start` gates the animation so multiple cards can stagger off the same
 *   IntersectionObserver hit without each running their own observer.
 * - Respects `prefers-reduced-motion`: snaps to the final value with no
 *   intermediate frames when the user has motion reduced.
 * - Returns `{ value, done }` so callers can pulse / reveal effects on
 *   completion (e.g. the underline that fills as the count progresses).
 */
function useCountUp(target: number, duration: number, start: boolean) {
  const [value, setValue] = useState(0);
  const [done, setDone]   = useState(false);

  useEffect(() => {
    if (!start) return;

    // Reduced-motion: jump to final immediately.
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setValue(target);
      setDone(true);
      return;
    }

    const begin = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min((now - begin) / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3); // ease-out cubic
      setValue(Math.round(target * eased));
      if (t < 1) {
        raf = requestAnimationFrame(tick);
      } else {
        setDone(true);
      }
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, duration, start]);

  return { value, done };
}

// ── Stats bar ────────────────────────────────────────────────────────────────
function StatTile({
  icon: Icon,
  target,
  suffix,
  label,
  startCount,
  index,
}: {
  icon: React.ElementType;
  target: number | null;
  suffix: string;
  label: string;
  startCount: boolean;
  index: number;
}) {
  // Stagger the count-up: each tile starts 120 ms after the previous so the
  // row feels like a wave instead of six counters firing simultaneously.
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!startCount) return;
    const id = window.setTimeout(() => setArmed(true), index * 120);
    return () => window.clearTimeout(id);
  }, [startCount, index]);

  // 1500 ms feels brisk for a single-digit number, leisurely for "25".
  const isNumeric = target !== null;
  const { value, done } = useCountUp(isNumeric ? target : 0, 1500, armed && isNumeric);

  return (
    <div
      className="group flex flex-col items-center text-center gap-2 animate-in fade-in slide-in-from-bottom-3 duration-700"
      style={{ animationDelay: `${60 * index}ms` }}
    >
      {/* Icon — pulses once when the count completes. */}
      <div
        className={cn(
          "h-10 w-10 rounded-2xl bg-gradient-to-br from-blue-500/15 to-blue-500/5 flex items-center justify-center ring-1 ring-blue-500/10 transition-all duration-300",
          done && "ring-blue-500/40 scale-105",
        )}
      >
        <Icon className="h-4 w-4 text-blue-600" aria-hidden />
      </div>

      {/* Number — tabular-nums keeps width steady as digits change. */}
      <span
        className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground tabular-nums"
        aria-live="polite"
      >
        {isNumeric ? (
          <>
            {value}
            <span
              className={cn(
                "inline-block transition-all duration-300",
                done ? "opacity-100 translate-y-0" : "opacity-0 translate-y-1",
              )}
            >
              {suffix}
            </span>
          </>
        ) : (
          // Non-numeric (NABH ✓): "stamp" reveal — scales down from 1.6× and
          // rotates slightly into place. Conveys certification without a
          // count that wouldn't make sense for a checkmark.
          <Check
            className={cn(
              "inline h-7 w-7 text-emerald-600 transition-all duration-500",
              startCount
                ? "opacity-100 scale-100 rotate-0"
                : "opacity-0 scale-[1.6] -rotate-12",
            )}
            strokeWidth={3}
            aria-label="Yes"
          />
        )}
      </span>

      {/* Animated underline — grows 0 → 2rem alongside the count using the
          same 1500 ms window so the bar visually tracks the count's ease. */}
      <span
        className="block h-[2px] rounded-full bg-gradient-to-r from-blue-500 to-cyan-400 transition-[width] duration-[1500ms] ease-out"
        style={{ width: armed ? "2rem" : "0px" }}
        aria-hidden
      />

      <span className="text-[11px] sm:text-xs text-muted-foreground font-medium tracking-wide uppercase">
        {label}
      </span>
    </div>
  );
}

function StatsSection() {
  const { t } = useI18n();
  const sectionRef = useRef<HTMLElement>(null);
  const inView = useInViewOnce(sectionRef, 0.3);

  return (
    <section
      ref={sectionRef}
      className="relative border-y bg-gradient-to-r from-muted/30 via-background to-muted/30"
      aria-label="Key statistics"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10 sm:py-12">
        <div className="grid grid-cols-3 sm:grid-cols-3 lg:grid-cols-6 gap-y-8 gap-x-4">
          {STATS.map((stat, i) => (
            <StatTile
              key={stat.labelKey}
              icon={stat.icon}
              target={stat.target}
              suffix={stat.suffix}
              label={t.home.stats[stat.labelKey]}
              startCount={inView}
              index={i}
            />
          ))}
        </div>
      </div>
    </section>
  );
}

// ── Why Saral ──────────────────────────────────────────────────────────────
function WhyRegencySection() {
  const { t, isHindi } = useI18n();
  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
      <div className="max-w-2xl">
        <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-600 mb-3">
          {t.home.why.eyebrow}
        </p>
        <h2 className={cn(
          "text-3xl sm:text-4xl lg:text-5xl font-bold tracking-tight text-balance",
          isHindi && "font-hindi"
        )}>
          {t.home.why.title}
        </h2>
        <p className={cn(
          "mt-4 text-base sm:text-lg text-muted-foreground leading-relaxed",
          isHindi && "font-hindi"
        )}>
          {t.home.why.subtitle}
        </p>
      </div>

      <div className="mt-12 grid sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5">
        {WHY_ITEMS.map(({ icon: Icon, key, tint, fg }, i) => (
          <div
            key={key}
            className="group relative overflow-hidden rounded-2xl border bg-card p-6 transition-all duration-300 hover:-translate-y-1 hover:shadow-xl hover:shadow-blue-500/5 hover:border-blue-500/30 animate-in fade-in slide-in-from-bottom-4 duration-700"
            style={{ animationDelay: `${80 * i}ms` }}
          >
            {/* Tinted gradient wash that intensifies on hover */}
            <div
              aria-hidden
              className={cn(
                "absolute inset-0 bg-gradient-to-br opacity-60 group-hover:opacity-100 transition-opacity duration-500",
                tint
              )}
            />
            {/* Diagonal shimmer sweep on hover */}
            <div
              aria-hidden
              className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/40 to-transparent"
            />

            <div className="relative">
              <div className={cn(
                "h-11 w-11 rounded-xl bg-background/80 backdrop-blur flex items-center justify-center ring-1 ring-border shadow-sm",
                fg
              )}>
                <Icon className="h-5 w-5" aria-hidden />
              </div>
              <h3 className={cn(
                "mt-5 text-base sm:text-lg font-semibold tracking-tight",
                isHindi && "font-hindi"
              )}>
                {t.home.why.items[key].title}
              </h3>
              <p className={cn(
                "mt-2 text-sm text-muted-foreground leading-relaxed",
                isHindi && "font-hindi"
              )}>
                {t.home.why.items[key].description}
              </p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

// ── Centers of Excellence ────────────────────────────────────────────────────
//
// Six flagship clinical programs surfaced from the verified institutional
// registry (REG-RAW-DATA-2026-V1). Each card shows one CoE with:
//   • A specialty-coloured icon chip (drawn from the same Lucide set used
//     elsewhere on the site so we don't introduce a new icon style).
//   • A short outcome-oriented blurb.
//   • A "tech first" / capability badge so the regional exclusivities
//     (PET-CT, TrueBeam STx, AI IVF, Bi-bag dialysis) get visible credit.
//
// Animation is intentionally restrained — a 60ms staggered fade-in only.
// The cards must read as institutional-credibility surfaces, not marketing
// fireworks.
const COE_ITEMS = [
  { key: "oncology",        icon: HeartPulse,  tint: "from-rose-500/15 to-rose-500/0",       fg: "text-rose-700",       ring: "hover:ring-rose-500/30"      },
  { key: "gastroenterology", icon: Activity,    tint: "from-emerald-500/15 to-emerald-500/0", fg: "text-emerald-700",    ring: "hover:ring-emerald-500/30"   },
  { key: "renal",            icon: Activity,    tint: "from-amber-500/15 to-amber-500/0",     fg: "text-amber-700",      ring: "hover:ring-amber-500/30"     },
  { key: "cardiac",          icon: HeartPulse,  tint: "from-cyan-500/15 to-cyan-500/0",       fg: "text-cyan-700",       ring: "hover:ring-cyan-500/30"      },
  { key: "neuro",            icon: Brain,       tint: "from-violet-500/15 to-violet-500/0",   fg: "text-violet-700",     ring: "hover:ring-violet-500/30"    },
  { key: "motherChild",      icon: Sparkles,    tint: "from-pink-500/15 to-pink-500/0",       fg: "text-pink-700",       ring: "hover:ring-pink-500/30"      },
] as const;

function CentersOfExcellenceSection() {
  const { t, isHindi } = useI18n();
  const coe = t.home.coe;

  return (
    <section className="relative bg-muted/30 border-y">
      {/* Subtle backdrop matching the hero's mesh-gradient vocabulary */}
      <div aria-hidden className="absolute inset-0 -z-10 overflow-hidden">
        <div className="absolute -top-24 -left-16 h-72 w-72 rounded-full bg-blue-500/8 blur-3xl motion-safe:animate-blob" />
        <div className="absolute -bottom-24 right-0 h-64 w-64 rounded-full bg-violet-500/8 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-9s" }} />
      </div>

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
        <div className="max-w-2xl mb-12">
          <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-600 mb-3">
            <Stethoscope className="inline h-3.5 w-3.5 mr-1.5 -mt-0.5" aria-hidden />
            {coe.eyebrow}
          </p>
          <h2 className={cn(
            "text-3xl sm:text-4xl font-bold tracking-tight text-balance",
            isHindi && "font-hindi",
          )}>
            {coe.title}
          </h2>
          <p className={cn("mt-3 text-muted-foreground", isHindi && "font-hindi")}>
            {coe.subtitle}
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
          {COE_ITEMS.map(({ key, icon: Icon, tint, fg, ring }, i) => {
            const item = coe.items[key as keyof typeof coe.items];
            return (
              <Card
                key={key}
                className={cn(
                  "relative overflow-hidden p-5 border-border bg-card",
                  "transition-all duration-300 hover:-translate-y-1 hover:shadow-lg hover:ring-2",
                  ring,
                  "animate-in fade-in slide-in-from-bottom-3 duration-700",
                )}
                style={{ animationDelay: `${60 * i}ms` }}
              >
                {/* Tinted gradient wash */}
                <div
                  aria-hidden
                  className={cn("absolute inset-0 bg-gradient-to-br opacity-40", tint)}
                />

                <div className="relative">
                  <div className="flex items-start justify-between gap-2 mb-3">
                    <div className={cn("h-10 w-10 rounded-xl bg-white shadow-sm flex items-center justify-center ring-1 ring-border")}>
                      <Icon className={cn("h-5 w-5", fg)} aria-hidden />
                    </div>
                    {/* "Tech first" capability badge */}
                    <span className={cn(
                      "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wider bg-white/80 backdrop-blur-sm ring-1 ring-border",
                      fg,
                    )}>
                      <Sparkles className="h-2.5 w-2.5" aria-hidden />
                      {item.badge}
                    </span>
                  </div>
                  <h3 className={cn(
                    "text-base font-bold tracking-tight mb-1.5",
                    isHindi && "font-hindi",
                  )}>
                    {item.title}
                  </h3>
                  <p className={cn(
                    "text-sm text-muted-foreground leading-relaxed",
                    isHindi && "font-hindi",
                  )}>
                    {item.description}
                  </p>
                </div>
              </Card>
            );
          })}
        </div>

        {/* Accreditation chip strip — visual proof of quality assurances.
            "4,000+ Healthcare Staff" moved out of here into the StatsSection
            and is no longer duplicated as a chip. */}
        <div className="mt-10 flex flex-wrap items-center justify-center gap-3 text-[11px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 text-emerald-700 font-semibold px-3 py-1 ring-1 ring-emerald-500/20">
            <Shield className="h-3 w-3" aria-hidden /> NABH Accredited
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-500/10 text-blue-700 font-semibold px-3 py-1 ring-1 ring-blue-500/20">
            <Shield className="h-3 w-3" aria-hidden /> NABL Lab Certified
          </span>
        </div>
      </div>
    </section>
  );
}

// ── Regional Firsts ─────────────────────────────────────────────────────────
//
// Four headline differentiators per the institutional registry. Each card
// is a credibility statement, not a feature description — the layout
// borrows from how award-winning hospital sites surface "firsts":
//   • Coloured gradient header strip with a corner ribbon ("UP's FIRST",
//     "ONLY IN KANPUR REGION", etc.) → reads as a credential at a glance.
//   • Large icon glyph centred in the header (medical / capability cue).
//   • Bold title + one short paragraph of context.
//   • Subtle hover lift + shimmer sweep for tactility.
//   • Decorative trophy watermark in the corner for the "first" branding.
//
// The 2×2 grid mirrors the layout the marketing brief sketched in ASCII;
// it collapses to a single column on mobile. Per-card gradients keep
// each "first" visually distinct so the eye can scan all four quickly.

interface RegionalFirstTheme {
  ribbonBg: string;       // ribbon strip background
  iconBg:   string;       // icon disc background
  headerBg: string;       // top accent gradient
  hoverRing: string;      // hover ring colour
  accent:   string;       // ribbon text colour (used on white ribbon variant)
}

const FIRSTS_THEMES: Record<"ivf" | "oncology" | "trauma" | "renal", {
  icon: React.ElementType;
  emoji: string;
  theme: RegionalFirstTheme;
}> = {
  ivf: {
    icon: Atom,
    emoji: "🔬",
    theme: {
      ribbonBg: "from-pink-500 to-fuchsia-600",
      iconBg:   "bg-pink-500/15 text-pink-700",
      headerBg: "from-pink-500/15 via-fuchsia-500/10 to-pink-500/0",
      hoverRing: "hover:ring-pink-500/40",
      accent:   "text-pink-700",
    },
  },
  oncology: {
    icon: Microscope,
    emoji: "🎗️",
    theme: {
      ribbonBg: "from-rose-600 to-red-600",
      iconBg:   "bg-rose-500/15 text-rose-700",
      headerBg: "from-rose-500/15 via-red-500/10 to-rose-500/0",
      hoverRing: "hover:ring-rose-500/40",
      accent:   "text-rose-700",
    },
  },
  trauma: {
    icon: Ambulance,
    emoji: "🚑",
    theme: {
      ribbonBg: "from-amber-500 to-orange-600",
      iconBg:   "bg-amber-500/15 text-amber-700",
      headerBg: "from-amber-500/15 via-orange-500/10 to-amber-500/0",
      hoverRing: "hover:ring-amber-500/40",
      accent:   "text-amber-700",
    },
  },
  renal: {
    icon: Droplets,
    emoji: "💧",
    theme: {
      ribbonBg: "from-cyan-500 to-blue-600",
      iconBg:   "bg-cyan-500/15 text-cyan-700",
      headerBg: "from-cyan-500/15 via-blue-500/10 to-cyan-500/0",
      hoverRing: "hover:ring-cyan-500/40",
      accent:   "text-cyan-700",
    },
  },
};

const FIRSTS_ORDER = ["ivf", "oncology", "trauma", "renal"] as const;

function RegionalFirstsSection() {
  const { t, isHindi } = useI18n();
  const firsts = t.home.firsts;

  return (
    <section className="relative overflow-hidden">
      {/* Mesh-gradient backdrop — cooled to the brand's blue/cyan/slate
          palette so this section sits in rhythm with the hero, CoE band
          and Aria teaser instead of breaking the cool-tone flow with
          amber. The amber accent is retained only on the trophy chip
          + ribbon corners where it actually serves the "achievement"
          framing — i.e. used as a *spot* colour, not a *field* colour. */}
      <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-slate-50/60 to-background dark:via-slate-900/30" />
      <div aria-hidden className="absolute -top-32 left-1/4 h-96 w-96 rounded-full bg-cyan-500/10 blur-3xl motion-safe:animate-blob" />
      <div aria-hidden className="absolute top-1/3 -right-24 h-80 w-80 rounded-full bg-blue-500/10 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-8s" }} />
      <div aria-hidden className="absolute -bottom-24 left-0 h-72 w-72 rounded-full bg-violet-500/10 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-14s" }} />

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
        {/* Section header */}
        <div className="max-w-2xl mx-auto text-center mb-12 sm:mb-14">
          <p className="inline-flex items-center gap-1.5 text-[11px] font-bold tracking-[0.22em] uppercase text-amber-700 mb-3 bg-amber-500/10 ring-1 ring-amber-500/20 px-3 py-1 rounded-full">
            <Trophy className="h-3.5 w-3.5" aria-hidden />
            {firsts.eyebrow}
          </p>
          <h2 className={cn(
            "text-3xl sm:text-4xl lg:text-5xl font-bold tracking-tight text-balance",
            isHindi && "font-hindi",
          )}>
            {firsts.title}
          </h2>
          <p className={cn(
            "mt-4 text-base text-muted-foreground max-w-xl mx-auto",
            isHindi && "font-hindi",
          )}>
            {firsts.subtitle}
          </p>
        </div>

        {/* 2 × 2 grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 sm:gap-6">
          {FIRSTS_ORDER.map((key, i) => {
            const cfg = FIRSTS_THEMES[key];
            const Icon = cfg.icon;
            const item = firsts.items[key];
            return (
              <Card
                key={key}
                className={cn(
                  "group relative overflow-hidden border-border bg-card",
                  "transition-all duration-500 hover:-translate-y-1.5 hover:shadow-2xl hover:shadow-amber-500/10",
                  "hover:ring-2", cfg.theme.hoverRing,
                  "animate-in fade-in slide-in-from-bottom-4 duration-700",
                )}
                style={{ animationDelay: `${100 * i}ms` }}
              >
                {/* Corner ribbon — the "FIRST" / "ONLY" / "24×7" callout.
                    Rotated 45° and positioned at the top-right corner so it
                    reads as a credential stamp without competing for layout. */}
                <div className="absolute top-0 right-0 z-10 overflow-hidden w-32 h-32 pointer-events-none">
                  <div className={cn(
                    "absolute top-6 -right-10 rotate-45 px-12 py-1 text-[9px] font-bold tracking-[0.18em] uppercase text-white shadow-md",
                    "bg-gradient-to-r", cfg.theme.ribbonBg,
                  )}>
                    {item.ribbon}
                  </div>
                </div>

                {/* Decorative trophy watermark in the bottom-right corner —
                    very low opacity so it reads as a subtle "achievement"
                    cue, not as a competing icon. */}
                <Trophy
                  className="absolute -bottom-3 -right-3 h-24 w-24 text-foreground/[0.04] rotate-12 pointer-events-none"
                  aria-hidden
                />

                {/* Header band with icon + emoji */}
                <div className={cn(
                  "relative px-5 pt-6 pb-5 bg-gradient-to-br",
                  cfg.theme.headerBg,
                )}>
                  {/* Diagonal shimmer sweep on hover — same vocabulary as
                      the specialty cards elsewhere on the site. */}
                  <div
                    aria-hidden
                    className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/40 to-transparent"
                  />
                  <div className="relative flex items-center gap-3">
                    <div className={cn(
                      "h-14 w-14 rounded-2xl flex items-center justify-center shrink-0 ring-1 ring-white/60 shadow-sm backdrop-blur-sm",
                      cfg.theme.iconBg,
                    )}>
                      {/* Emoji on top, Lucide icon at half-opacity behind it
                          for layered depth — the emoji carries the cultural
                          shorthand, the icon adds the medical formality. */}
                      <span className="relative text-2xl leading-none">
                        <Icon className="absolute -inset-0.5 h-7 w-7 opacity-30" aria-hidden />
                        <span aria-hidden>{cfg.emoji}</span>
                      </span>
                    </div>
                    {/* Brief one-word "topic" pill that mirrors the ribbon
                        colour — gives the card a strong identifier in the
                        first 200ms of glance. */}
                    <span className={cn(
                      "text-[10px] font-bold tracking-[0.2em] uppercase",
                      cfg.theme.accent,
                    )}>
                      {key === "ivf"      && "Fertility"}
                      {key === "oncology" && "Cancer Care"}
                      {key === "trauma"   && "Emergency"}
                      {key === "renal"    && "Kidney Care"}
                    </span>
                  </div>
                </div>

                {/* Body */}
                <div className="relative px-5 pb-6 pt-3">
                  <h3 className={cn(
                    "text-lg sm:text-xl font-bold tracking-tight leading-snug mb-2",
                    isHindi && "font-hindi",
                  )}>
                    {item.title}
                  </h3>
                  <p className={cn(
                    "text-sm text-muted-foreground leading-relaxed",
                    isHindi && "font-hindi",
                  )}>
                    {item.description}
                  </p>
                </div>
              </Card>
            );
          })}
        </div>

        {/* Reassurance line below the grid */}
        <p className="mt-10 text-center text-xs text-muted-foreground max-w-lg mx-auto">
          <Award className="inline h-3.5 w-3.5 mr-1 -mt-0.5 text-amber-600" aria-hidden />
          Verified per Saral corporate operational registry · REG-RAW-DATA-2026
        </p>
      </div>
    </section>
  );
}

// ── Specialties ──────────────────────────────────────────────────────────────
function SpecialtiesSection() {
  const { t, isHindi } = useI18n();
  const { data, isLoading } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <section className="relative bg-muted/30 border-y">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
        <div className="flex flex-wrap items-end justify-between gap-4 mb-12">
          <div className="max-w-2xl">
            <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-600 mb-3">
              <Activity className="inline h-3.5 w-3.5 mr-1.5 -mt-0.5" aria-hidden />
              SPECIALTIES
            </p>
            <h2 className={cn(
              "text-3xl sm:text-4xl font-bold tracking-tight text-balance",
              isHindi && "font-hindi"
            )}>
              {t.home.specialties.title}
            </h2>
            <p className={cn("mt-3 text-muted-foreground", isHindi && "font-hindi")}>
              {t.home.specialties.subtitle}
            </p>
          </div>
          <Button variant="ghost" className="group hidden sm:inline-flex" asChild>
            <Link href="/specialties">
              {t.common.viewAll}
              <ArrowRight className="h-4 w-4 ml-1.5 group-hover:translate-x-0.5 transition-transform" aria-hidden />
            </Link>
          </Button>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3 sm:gap-4">
          {isLoading
            ? Array.from({ length: 10 }).map((_, i) => (
                <Skeleton key={i} className="h-40 rounded-2xl" />
              ))
            : (data ?? []).map((spec: Specialty, i) => {
                const theme = getSpecialtyTheme(spec.name);
                return (
                  <Link
                    key={spec.id}
                    href={`/doctors?specialty=${encodeURIComponent(spec.name)}`}
                    className="group animate-in fade-in slide-in-from-bottom-3 duration-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-2xl"
                    style={{ animationDelay: `${40 * i}ms` }}
                  >
                    <Card
                      className={cn(
                        "h-40 relative overflow-hidden flex flex-col items-center justify-center gap-2.5 text-center p-4",
                        "bg-card border-border transition-all duration-300 cursor-pointer",
                        "hover:-translate-y-1 hover:shadow-lg hover:ring-2",
                        theme.ring, theme.glow,
                      )}
                    >
                      {/* Tinted gradient wash that intensifies on hover */}
                      <div
                        aria-hidden
                        className={cn(
                          "absolute inset-0 bg-gradient-to-br opacity-30 group-hover:opacity-70 transition-opacity duration-500",
                          theme.bg,
                        )}
                      />
                      {/* Diagonal shimmer sweep on hover */}
                      <div
                        aria-hidden
                        className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/40 to-transparent"
                      />

                      <SpecialtyIconChip name={spec.name} size="md" className="relative z-10" />

                      <p
                        className={cn(
                          "relative text-sm font-bold leading-tight text-foreground transition-colors",
                          isHindi && "font-hindi text-xs",
                        )}
                      >
                        {isHindi ? spec.name_hi : spec.name}
                      </p>
                      <p className="relative text-[11px] text-muted-foreground">
                        {spec.doctor_count} {t.home.stats.doctors}
                      </p>
                    </Card>
                  </Link>
                );
              })}
        </div>

        <div className="mt-10 text-center sm:hidden">
          <Button variant="outline" asChild>
            <Link href="/specialties">
              {t.common.viewAll} <ChevronRight className="h-4 w-4 ml-1" aria-hidden />
            </Link>
          </Button>
        </div>
      </div>
    </section>
  );
}

// ── Hospitals ────────────────────────────────────────────────────────────────
// ── Hospital card city palettes ─────────────────────────────────────────────
// Same map used on the dedicated /hospitals page so the same facility reads
// as the same colour wherever it appears across the marketing surfaces.
const HOSPITAL_CITY_THEME: Record<string, {
  banner: string;
  ring: string;
  accent: string;
  pillBg: string;
}> = {
  Kanpur:    { banner: "from-blue-500 via-blue-600 to-indigo-600",     ring: "hover:ring-blue-500/40",    accent: "text-blue-700",    pillBg: "bg-blue-500/10"    },
  Lucknow:   { banner: "from-purple-500 via-fuchsia-500 to-pink-500",  ring: "hover:ring-fuchsia-500/40", accent: "text-fuchsia-700", pillBg: "bg-fuchsia-500/10" },
  Gorakhpur: { banner: "from-emerald-500 via-teal-500 to-cyan-500",    ring: "hover:ring-emerald-500/40", accent: "text-emerald-700", pillBg: "bg-emerald-500/10" },
};
const DEFAULT_HOSPITAL_THEME = HOSPITAL_CITY_THEME.Kanpur;

function HospitalMiniStat({
  icon: Icon, value, label, pillBg, accent,
}: {
  icon: React.ElementType;
  value: number;
  label: string;
  pillBg: string;
  accent: string;
}) {
  return (
    <div className={cn("flex items-center gap-2 rounded-lg p-2.5", pillBg)}>
      <div className="h-7 w-7 rounded-full bg-background/80 flex items-center justify-center shrink-0">
        <Icon className={cn("h-3.5 w-3.5", accent)} aria-hidden />
      </div>
      <div className="min-w-0">
        <p className="text-base font-bold leading-none tabular-nums">{value}</p>
        <p className="text-[10px] text-muted-foreground mt-0.5 truncate">{label}</p>
      </div>
    </div>
  );
}

function HospitalsSection() {
  const { t, isHindi } = useI18n();
  const { data, isLoading } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
      <div className="max-w-2xl mb-12">
        <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-600 mb-3">
          <Building2 className="inline h-3.5 w-3.5 mr-1.5 -mt-0.5" aria-hidden />
          HOSPITALS
        </p>
        <h2 className={cn(
          "text-3xl sm:text-4xl font-bold tracking-tight text-balance",
          isHindi && "font-hindi"
        )}>
          {t.home.hospitals.title}
        </h2>
        <p className={cn("mt-3 text-muted-foreground", isHindi && "font-hindi")}>
          {t.home.hospitals.subtitle}
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-5 sm:gap-6">
        {isLoading
          ? Array.from({ length: 3 }).map((_, i) => (
              <Skeleton key={i} className="h-[28rem] rounded-2xl" />
            ))
          : (data ?? []).map((hospital: HospitalSummary, i) => {
              const theme = HOSPITAL_CITY_THEME[hospital.city] ?? DEFAULT_HOSPITAL_THEME;
              return (
                <Link
                  key={hospital.id}
                  href={`/hospitals/${hospital.id}`}
                  className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-2xl animate-in fade-in slide-in-from-bottom-4 duration-700"
                  style={{ animationDelay: `${100 * i}ms` }}
                >
                  <Card
                    className={cn(
                      "relative h-full overflow-hidden flex flex-col",
                      "border-border transition-all duration-300",
                      "hover:-translate-y-1 hover:shadow-2xl hover:shadow-blue-500/10",
                      "hover:ring-2", theme.ring,
                    )}
                  >
                    {/* City-themed banner — same recipe as the /hospitals page */}
                    <div className={cn(
                      "relative h-32 overflow-hidden bg-gradient-to-br text-white",
                      theme.banner,
                    )}>
                      {/* Drifting blurred orb */}
                      <div
                        aria-hidden
                        className="absolute -top-12 -right-12 h-40 w-40 rounded-full bg-white/15 blur-2xl motion-safe:animate-blob"
                      />
                      {/* Shimmer sweep on hover */}
                      <div
                        aria-hidden
                        className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/30 to-transparent"
                      />
                      {/* Building glyph + city + established year */}
                      <div className="absolute inset-0 flex items-center justify-between px-5">
                        <Building2 className="h-12 w-12 text-white/80" aria-hidden />
                        <div className="text-right">
                          <p className="text-[10px] font-bold tracking-[0.2em] uppercase opacity-90">
                            <MapPin className="inline h-3 w-3 mr-1" aria-hidden />
                            {hospital.city}
                          </p>
                          {hospital.established_year && (
                            <p className="text-[10px] opacity-75 mt-0.5">
                              {t.hospitalsPage.establishedLabel} {hospital.established_year}
                            </p>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Card body */}
                    <div className="flex flex-col flex-1 p-5 gap-4">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className={cn(
                          "font-bold text-lg leading-tight tracking-tight group-hover:text-blue-700 transition-colors",
                          isHindi && "font-hindi"
                        )}>
                          {hospital.name}
                        </h3>
                        {hospital.nabh_accredited && (
                          <Badge variant="success" className="shrink-0 gap-1 text-[10px] font-semibold">
                            <Shield className="h-3 w-3" aria-hidden />
                            NABH
                          </Badge>
                        )}
                      </div>

                      {/* Mini stats grid — beds + ICU */}
                      <div className="grid grid-cols-2 gap-2">
                        <HospitalMiniStat
                          icon={Bed}
                          value={hospital.total_beds}
                          label={t.hospitalsPage.bedsLabel}
                          pillBg={theme.pillBg}
                          accent={theme.accent}
                        />
                        <HospitalMiniStat
                          icon={Activity}
                          value={hospital.icu_beds}
                          label={t.hospitalsPage.icuLabel}
                          pillBg={theme.pillBg}
                          accent={theme.accent}
                        />
                      </div>

                      {/* Address */}
                      <p className="text-xs text-muted-foreground leading-relaxed line-clamp-2 flex-1">
                        {hospital.address}
                      </p>

                      {/* Phones — main + emergency */}
                      <div className="grid grid-cols-2 gap-2 pt-3 border-t">
                        <a
                          href={`tel:${hospital.phone.replace(/-/g, "")}`}
                          onClick={(e) => e.stopPropagation()}
                          className="flex items-center gap-1.5 text-xs font-medium hover:text-blue-700"
                          aria-label={`Call ${hospital.name}`}
                        >
                          <Phone className="h-3.5 w-3.5 text-blue-600" aria-hidden />
                          <span className="truncate">{hospital.phone}</span>
                        </a>
                        {hospital.emergency_phone && (
                          <a
                            href={`tel:${hospital.emergency_phone.replace(/-/g, "")}`}
                            onClick={(e) => e.stopPropagation()}
                            className="flex items-center gap-1.5 text-xs font-medium text-rose-700 hover:text-rose-800"
                            aria-label={`Emergency line for ${hospital.name}`}
                          >
                            <Siren className="h-3.5 w-3.5" aria-hidden />
                            <span className="truncate">{t.hospitalsPage.callEmergency}</span>
                          </a>
                        )}
                      </div>

                      {/* CTA */}
                      <span className="inline-flex items-center justify-between gap-1 text-xs font-semibold text-muted-foreground group-hover:text-blue-700 pt-1">
                        {t.hospitalsPage.viewDetails}
                        <ArrowRight className="h-3.5 w-3.5 group-hover:translate-x-0.5 transition-transform" aria-hidden />
                      </span>
                    </div>
                  </Card>
                </Link>
              );
            })}
      </div>
    </section>
  );
}

// ── Aria teaser ──────────────────────────────────────────────────────────────
// ── Aria interactive teaser ──────────────────────────────────────────────────
//
// Two-column layout (left: pitch + CTAs, right: live chat preview that
// cycles through symptom scenarios). The chat preview is purely client-side
// theatre — it doesn't actually call the AI — but it gives the visitor an
// immediate, visceral sense of what Aria does without them having to open
// the chatbot first. Clicking any of the "Try asking…" chips opens the real
// Aria panel so the demo and the product flow are continuous.

interface AriaScene {
  /** Which Aria capability this scene demos — drives the badge copy. */
  feature?:  "search" | "booking" | "multilingual" | "voice";
  user:      { en: string; hi: string };
  shortLabel:{ en: string; hi: string };
  icon:      React.ElementType;
  specialty: { en: string; hi: string };
  count:     number;
  pillBg:    string;
  pillRing:  string;
}

// Feature-demo scenes. Each scene maps a real user prompt to the actual
// Aria capability it triggers (live doctor lookup, in-chat booking flow,
// multilingual reply, voice round-trip). The teaser cycles through them
// to teach first-time visitors what Aria can do without making them open
// the chat first. The `feature` and `featureLabel` fields are surfaced
// as a coloured pill above each response to make the capability legible.
type AriaSceneFeature = "search" | "booking" | "multilingual" | "voice";

const ARIA_SCENES: AriaScene[] = [
  {
    feature: "search",
    user:       { en: "Find a cardiologist in Kanpur",            hi: "कानपुर में हृदय रोग विशेषज्ञ खोजें" },
    shortLabel: { en: "Find a doctor",                             hi: "डॉक्टर खोजें" },
    icon: HeartPulse,
    specialty:  { en: "Cardiology",                                hi: "हृदय रोग" },
    count: 3,
    pillBg:   "bg-rose-500/25",
    pillRing: "ring-rose-200/40",
  },
  {
    feature: "booking",
    user:       { en: "Book an OPD appointment",                   hi: "OPD अपॉइंटमेंट बुक करें" },
    shortLabel: { en: "Book in chat",                              hi: "चैट में बुकिंग" },
    icon: Calendar,
    specialty:  { en: "Guided 3-step booking",                     hi: "3-स्टेप बुकिंग" },
    count: 0,
    pillBg:   "bg-cyan-500/25",
    pillRing: "ring-cyan-200/40",
  },
  {
    feature: "multilingual",
    user:       { en: "मुझे किडनी का डॉक्टर चाहिए",                hi: "मुझे किडनी का डॉक्टर चाहिए" },
    shortLabel: { en: "हिंदी में पूछें",                            hi: "Hindi में पूछें" },
    icon: Sparkles,
    specialty:  { en: "Nephrology",                                hi: "किडनी विज्ञान" },
    count: 2,
    pillBg:   "bg-violet-500/25",
    pillRing: "ring-violet-200/40",
  },
  {
    feature: "voice",
    user:       { en: "🎙️  Tap mic — \"Lab report download\"",     hi: "🎙️  माइक दबाएँ — \"लैब रिपोर्ट\"" },
    shortLabel: { en: "Voice & listen",                            hi: "बोलें व सुनें" },
    icon: MessageCircle,
    specialty:  { en: "Step-by-step instructions",                 hi: "चरणबद्ध निर्देश" },
    count: 0,
    pillBg:   "bg-emerald-500/25",
    pillRing: "ring-emerald-200/40",
  },
];

/**
 * Reveals `text` one character at a time at ~35ms/char. Resets whenever
 * `seed` changes (used here to reset the typewriter when the chat scene
 * cycles). For `prefers-reduced-motion: reduce`, snaps to the full string.
 */
function useTypewriter(text: string, speed: number, seed: number) {
  const [out, setOut] = useState("");
  useEffect(() => {
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { setOut(text); return; }

    setOut("");
    let i = 0;
    const id = window.setInterval(() => {
      i += 1;
      setOut(text.slice(0, i));
      if (i >= text.length) window.clearInterval(id);
    }, speed);
    return () => window.clearInterval(id);
  }, [text, speed, seed]);
  return out;
}

function AriaChatPreview({ isHindi, onOpenAria }: { isHindi: boolean; onOpenAria: () => void }) {
  const { t } = useI18n();
  const [idx, setIdx] = useState(0);
  const [stage, setStage] = useState<"typing-user" | "typing-aria" | "response">("typing-user");

  const scene = ARIA_SCENES[idx];

  // Stage timeline per scene (total ~6.5s):
  //   0s     — user message starts typing
  //   2.0s   — user message complete, Aria "thinking" dots appear
  //   3.0s   — Aria response bubble reveals
  //   6.5s   — advance to the next scene
  useEffect(() => {
    setStage("typing-user");
    const t1 = window.setTimeout(() => setStage("typing-aria"), 2000);
    const t2 = window.setTimeout(() => setStage("response"),   3000);
    const t3 = window.setTimeout(() => setIdx((i) => (i + 1) % ARIA_SCENES.length), 6500);
    return () => { window.clearTimeout(t1); window.clearTimeout(t2); window.clearTimeout(t3); };
  }, [idx]);

  const userText  = isHindi ? scene.user.hi      : scene.user.en;
  const specialty = isHindi ? scene.specialty.hi : scene.specialty.en;
  const typed = useTypewriter(userText, 35, idx);

  return (
    <div
      className="relative w-full max-w-md mx-auto rounded-3xl border border-white/20 bg-white/10 backdrop-blur-xl shadow-2xl shadow-blue-900/30 overflow-hidden animate-in fade-in slide-in-from-bottom-4 duration-700"
      aria-hidden
    >
      {/* Card header — AI girl avatar + live status. Uses the same
          ``AriaIcon`` portrait component the rest of the Aria UI uses,
          so the teaser stays visually consistent with the actual chat
          widget the visitor will interact with after clicking. */}
      <div className="flex items-center gap-3 px-5 py-4 border-b border-white/10">
        <div className="shrink-0 rounded-full ring-2 ring-white/40 ring-offset-2 ring-offset-transparent shadow-lg shadow-cyan-500/40">
          <AriaIcon state="speaking" size="md" />
        </div>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-bold text-white leading-none">Aria</p>
          <p className="text-[11px] text-cyan-100/90 mt-1 flex items-center gap-1.5">
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-300 motion-safe:animate-ping opacity-75" />
              <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-300" />
            </span>
            {t.home.aria.status}
          </p>
        </div>
        <MessageCircle className="h-4 w-4 text-white/50" aria-hidden />
      </div>

      {/* Chat body — fixed height so scene swaps don't jump the layout */}
      <div className="px-5 pt-5 pb-2 min-h-[14rem] flex flex-col gap-3 justify-end">
        {/* User bubble — typewriter */}
        <div
          key={`u-${idx}`}
          className="self-end max-w-[85%] rounded-2xl rounded-br-md bg-white text-blue-900 px-4 py-2.5 text-sm leading-snug shadow-md animate-in fade-in slide-in-from-bottom-2 duration-300"
        >
          {typed}
          {stage === "typing-user" && (
            <span className="ml-0.5 inline-block w-[2px] h-3.5 align-middle bg-blue-500 motion-safe:animate-pulse" />
          )}
        </div>

        {/* Aria thinking dots OR full response — never both */}
        {stage === "typing-aria" && (
          <div className="self-start max-w-[60%] rounded-2xl rounded-bl-md bg-white/15 backdrop-blur px-4 py-3 ring-1 ring-white/10 animate-in fade-in zoom-in-95 duration-300">
            <span className="inline-flex gap-1">
              <span className="h-1.5 w-1.5 rounded-full bg-white motion-safe:animate-pulse-dot" />
              <span className="h-1.5 w-1.5 rounded-full bg-white motion-safe:animate-pulse-dot" style={{ animationDelay: "0.18s" }} />
              <span className="h-1.5 w-1.5 rounded-full bg-white motion-safe:animate-pulse-dot" style={{ animationDelay: "0.36s" }} />
            </span>
          </div>
        )}

        {stage === "response" && (
          <div
            key={`a-${idx}`}
            className="self-start max-w-[92%] rounded-2xl rounded-bl-md bg-white/15 backdrop-blur px-4 py-3 ring-1 ring-white/10 animate-in fade-in slide-in-from-bottom-2 duration-500 space-y-2"
          >
            {/* Feature-capability badge — tells the visitor WHICH Aria
                capability is being demoed in this scene. */}
            {scene.feature && (
              <span className="inline-flex items-center gap-1 rounded-full bg-white/20 ring-1 ring-white/30 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                <Sparkles className="h-2.5 w-2.5" aria-hidden />
                {scene.feature === "search"       && t.home.aria.featureDoctorSearch}
                {scene.feature === "booking"      && t.home.aria.featureBooking}
                {scene.feature === "multilingual" && t.home.aria.featureMultilingual}
                {scene.feature === "voice"        && t.home.aria.featureVoice}
              </span>
            )}

            {/* Specialty/result pill */}
            <div className={cn(
              "inline-flex items-center gap-2 rounded-full px-3 py-1 ring-1 text-white text-sm font-semibold",
              scene.pillBg, scene.pillRing,
            )}>
              <scene.icon className="h-4 w-4" aria-hidden />
              <span>→ {specialty}</span>
            </div>

            {/* Scene-specific copy: doctor count for search/multilingual,
                booking flow hint for booking, voice cue for voice. */}
            {(scene.feature === "search" || scene.feature === "multilingual") && scene.count > 0 && (
              <p className="text-xs text-white/85 leading-relaxed">
                <span className="tabular-nums font-bold text-white">{scene.count}</span>{" "}
                {t.home.aria.doctorsAvailable}
              </p>
            )}
            {scene.feature === "booking" && (
              <p className="text-xs text-white/85 leading-relaxed flex items-center gap-1.5">
                <Check className="h-3 w-3 text-emerald-300" aria-hidden />
                <span>Specialty → Doctor → Slot · confirmed in chat</span>
              </p>
            )}
            {scene.feature === "voice" && (
              <p className="text-xs text-white/85 leading-relaxed flex items-center gap-1.5">
                <span className="relative inline-flex h-2 w-2">
                  <span className="absolute inset-0 rounded-full bg-emerald-300 motion-safe:animate-ping" />
                  <span className="relative inline-block h-2 w-2 rounded-full bg-emerald-300" />
                </span>
                <span>Aria will reply with audio you can play back</span>
              </p>
            )}
          </div>
        )}
      </div>

      {/* Footer — "Try asking" suggestion chips */}
      <div className="px-5 pb-5 pt-2 border-t border-white/10">
        <p className="text-[10px] font-semibold tracking-wider uppercase text-white/60 mb-2.5 flex items-center gap-1.5">
          <Sparkles className="h-3 w-3" aria-hidden />
          {t.home.aria.tryLabel}
        </p>
        <div className="flex flex-wrap gap-1.5">
          {ARIA_SCENES.map((s, i) => {
            const active = i === idx;
            return (
              <button
                key={i}
                type="button"
                onClick={onOpenAria}
                className={cn(
                  "text-xs px-3 py-1.5 rounded-full border transition-all duration-300",
                  active
                    ? "bg-white text-blue-700 border-white shadow-md shadow-cyan-300/30"
                    : "bg-white/5 text-white/85 border-white/20 hover:bg-white/15 hover:border-white/40",
                )}
                aria-label={`Open Aria with ${s.shortLabel.en}`}
              >
                {isHindi ? s.shortLabel.hi : s.shortLabel.en}
              </button>
            );
          })}
        </div>
      </div>

      {/* Fake input bar — visual only, opens real Aria on click */}
      <button
        type="button"
        onClick={onOpenAria}
        className="group/in w-full flex items-center gap-2 px-5 py-3 bg-white/5 border-t border-white/10 text-left hover:bg-white/10 transition-colors"
      >
        <span className="text-xs text-white/60 flex-1 truncate">
          {isHindi ? "अपने लक्षण बताएं..." : "Describe your symptoms..."}
        </span>
        <span className="h-8 w-8 rounded-full bg-white text-blue-700 flex items-center justify-center shadow-md shadow-cyan-300/30 group-hover/in:scale-110 transition-transform">
          <SendHorizonal className="h-3.5 w-3.5" aria-hidden />
        </span>
      </button>
    </div>
  );
}

function AriaTeaserSection() {
  const { t, isHindi } = useI18n();
  const setAriaOpen = useAppStore((s) => s.setAriaOpen);

  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-20 sm:pb-24">
      <div className="relative overflow-hidden rounded-3xl p-8 sm:p-12 lg:p-14 text-white">
        {/* ─── Background layers ──────────────────────────────────────── */}
        {/* Animated brand gradient base */}
        <div
          aria-hidden
          className="absolute inset-0 -z-10 bg-gradient-to-br from-blue-700 via-blue-600 to-cyan-500 bg-[length:200%_200%] motion-safe:animate-gradient-shift"
        />
        {/* Drifting orbs — same vocabulary as the home hero */}
        <div aria-hidden className="absolute top-0 right-0 h-72 w-72 rounded-full bg-cyan-300/20 blur-3xl motion-safe:animate-blob" />
        <div aria-hidden className="absolute -bottom-16 -left-12 h-80 w-80 rounded-full bg-indigo-400/20 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-8s" }} />
        <div aria-hidden className="absolute top-1/3 left-1/2 h-64 w-64 rounded-full bg-fuchsia-400/10 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-14s" }} />

        {/* Faint dot grid for depth */}
        <div
          aria-hidden
          className="absolute inset-0 -z-10 opacity-[0.07] [background-image:radial-gradient(#fff_1px,transparent_1px)] [background-size:24px_24px] [mask-image:radial-gradient(ellipse_at_center,#000_30%,transparent_70%)]"
        />

        {/* Floating sparkle particles */}
        {[...Array(6)].map((_, i) => (
          <Sparkles
            key={i}
            aria-hidden
            className="absolute h-3 w-3 text-white/40 motion-safe:animate-float pointer-events-none"
            style={{
              top:  `${15 + (i * 11) % 70}%`,
              left: `${8 + (i * 17) % 84}%`,
              animationDelay: `${i * 0.6}s`,
              animationDuration: `${4 + (i % 3)}s`,
            }}
          />
        ))}

        {/* ─── Two-column content ─────────────────────────────────────── */}
        <div className="relative grid lg:grid-cols-2 gap-10 lg:gap-14 items-center">

          {/* Left — pitch + CTAs */}
          <div className="text-center lg:text-left">
            {/* Eyebrow */}
            <div className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/10 backdrop-blur px-3 py-1 text-[11px] font-semibold tracking-[0.18em] uppercase text-white animate-in fade-in slide-in-from-bottom-2 duration-700">
              <Sparkles className="h-3.5 w-3.5" aria-hidden />
              {t.home.aria.eyebrow}
            </div>

            {/* Headline — animated gradient text */}
            <h2
              className={cn(
                "mt-5 font-bold tracking-tight leading-[1.05] text-balance",
                "text-4xl sm:text-5xl lg:text-6xl",
                "animate-in fade-in slide-in-from-bottom-3 duration-700",
                isHindi && "font-hindi",
              )}
              style={{ animationDelay: "80ms" }}
            >
              <span className="block">{t.home.aria.title}</span>
              <span className="block bg-clip-text text-transparent bg-gradient-to-r from-white via-cyan-100 to-white bg-[length:200%_auto] motion-safe:animate-gradient-shift">
                {t.home.aria.subtitle.split("—")[0].trim()}
              </span>
            </h2>

            {/* Description */}
            <p
              className={cn(
                "mt-5 text-base sm:text-lg text-white/85 leading-relaxed max-w-xl mx-auto lg:mx-0",
                "animate-in fade-in slide-in-from-bottom-4 duration-700",
                isHindi && "font-hindi",
              )}
              style={{ animationDelay: "160ms" }}
            >
              {t.home.aria.description}
            </p>

            {/* Live status pill */}
            <div
              className="mt-6 inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/5 backdrop-blur px-3 py-1.5 text-xs text-white/90 animate-in fade-in duration-700"
              style={{ animationDelay: "240ms" }}
            >
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-300 motion-safe:animate-ping opacity-75" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-300" />
              </span>
              <span className="font-medium">{t.home.aria.status}</span>
            </div>

            {/* "How Aria helps you" — 3-step onboarding strip. Teaches
                first-time visitors the input-process-output loop without
                making them open the chat. Numbered badges + connected
                lines mirror common product-tour visuals. */}
            <div
              className="mt-7 rounded-2xl border border-white/15 bg-white/5 backdrop-blur p-4 animate-in fade-in slide-in-from-bottom-4 duration-700"
              style={{ animationDelay: "300ms" }}
            >
              <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-cyan-100/90 mb-3 flex items-center gap-1.5">
                <Sparkles className="h-3 w-3" aria-hidden />
                {t.home.aria.howItWorks}
              </p>
              <ol className="grid grid-cols-1 sm:grid-cols-3 gap-3 sm:gap-0 relative">
                {[
                  { n: 1, text: t.home.aria.howStep1, icon: MessageCircle },
                  { n: 2, text: t.home.aria.howStep2, icon: Sparkles      },
                  { n: 3, text: t.home.aria.howStep3, icon: Check         },
                ].map(({ n, text, icon: StepIcon }, i, arr) => (
                  <li key={n} className="relative flex sm:flex-col items-start sm:items-center text-left sm:text-center gap-2.5 sm:gap-2">
                    {/* Connector line between steps (desktop) */}
                    {i < arr.length - 1 && (
                      <span
                        aria-hidden
                        className="hidden sm:block absolute top-3 left-[55%] w-[90%] h-px bg-gradient-to-r from-cyan-200/60 to-cyan-200/0"
                      />
                    )}
                    <span className="relative h-6 w-6 sm:h-7 sm:w-7 rounded-full bg-white text-blue-700 flex items-center justify-center text-[11px] font-bold shadow-md shadow-cyan-300/30 shrink-0">
                      {n}
                    </span>
                    <span className="text-[11px] sm:text-xs text-white/90 leading-snug">
                      <StepIcon className="hidden sm:inline h-3 w-3 mr-1 -mt-0.5 text-cyan-200" aria-hidden />
                      {text}
                    </span>
                  </li>
                ))}
              </ol>
            </div>

            {/* Feature chips — 4 capabilities Aria ships with. Each chip
                opens the chatbot so curious users can dive straight in. */}
            <div
              className="mt-4 flex flex-wrap gap-2 justify-center lg:justify-start animate-in fade-in slide-in-from-bottom-4 duration-700"
              style={{ animationDelay: "360ms" }}
            >
              {[
                { label: t.home.aria.featureDoctorSearch, icon: Users     },
                { label: t.home.aria.featureBooking,      icon: Calendar  },
                { label: t.home.aria.featureMultilingual, icon: Sparkles  },
                { label: t.home.aria.featureVoice,        icon: MessageCircle },
              ].map(({ label, icon: ChipIcon }) => (
                <button
                  key={label}
                  type="button"
                  onClick={() => setAriaOpen(true)}
                  className="group inline-flex items-center gap-1.5 rounded-full bg-white/10 hover:bg-white/20 border border-white/20 hover:border-white/40 backdrop-blur px-3 py-1 text-[11px] font-semibold text-white transition-all hover:-translate-y-0.5"
                >
                  <ChipIcon className="h-3 w-3 text-cyan-200 group-hover:text-white transition-colors" aria-hidden />
                  {label}
                </button>
              ))}
            </div>

            {/* "Talk to Aria" + "Book an Appointment" CTAs removed
                May 2026 — the 4 feature chips above (Find a Specialist /
                Book in Chat / Hindi + English / Voice & Listen) already
                open the Aria panel on tap, and a "Book an Appointment"
                CTA also lives in the FinalCTASection below. Removing the
                duplicate large buttons reduces visual noise in the teaser
                without losing any conversion path. */}
          </div>

          {/* Right — live cycling chat preview */}
          <div
            className="relative animate-in fade-in slide-in-from-right-4 duration-700"
            style={{ animationDelay: "200ms" }}
          >
            <AriaChatPreview isHindi={isHindi} onOpenAria={() => setAriaOpen(true)} />
          </div>
        </div>
      </div>
    </section>
  );
}

// ── Final CTA ────────────────────────────────────────────────────────────────
function FinalCTASection() {
  const { t, isHindi } = useI18n();

  const trustPills = [
    { icon: BadgeCheck, label: t.home.cta.trust1 },
    { icon: Clock,      label: t.home.cta.trust2 },
    { icon: Shield,     label: t.home.cta.trust3 },
  ];

  return (
    <section className="relative overflow-hidden border-t">
      {/* Mesh-gradient backdrop — softer than the hero but using the same
          drifting-blob vocabulary so the section reads as part of the same
          family. */}
      <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-blue-50/40 to-background dark:via-blue-950/20" />
      <div aria-hidden className="absolute -top-20 left-1/4 h-[24rem] w-[24rem] rounded-full bg-blue-500/15 blur-3xl motion-safe:animate-blob" />
      <div aria-hidden className="absolute -bottom-20 right-1/4 h-[22rem] w-[22rem] rounded-full bg-cyan-400/15 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-9s" }} />
      <div
        aria-hidden
        className="absolute inset-0 -z-10 opacity-[0.04] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_center,#000_30%,transparent_70%)]"
      />

      <div className="relative max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24 text-center">
        {/* Decorative top sparkle — pulls the eye into the section */}
        <div className="inline-flex items-center justify-center h-12 w-12 rounded-2xl bg-gradient-to-br from-blue-500 to-cyan-400 shadow-xl shadow-blue-500/40 mb-5 motion-safe:animate-float">
          <Sparkles className="h-6 w-6 text-white" aria-hidden />
        </div>

        <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-600 mb-3">
          {t.home.cta.eyebrow}
        </p>

        <h2 className={cn(
          "text-3xl sm:text-4xl lg:text-5xl font-bold tracking-tight text-balance leading-[1.1]",
          isHindi && "font-hindi"
        )}>
          {t.home.cta.title}
        </h2>
        <p className={cn(
          "mt-4 text-base sm:text-lg text-muted-foreground max-w-xl mx-auto leading-relaxed",
          isHindi && "font-hindi"
        )}>
          {t.home.cta.subtitle}
        </p>

        {/* CTAs */}
        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <Button
            size="lg"
            className="h-12 px-6 shadow-xl shadow-blue-500/30 hover:shadow-blue-500/40 transition-shadow group/cta"
            asChild
          >
            <Link href="/appointments">
              <Calendar className="h-5 w-5 mr-2" aria-hidden />
              {t.home.cta.primary}
              <ArrowRight className="h-4 w-4 ml-1 group-hover/cta:translate-x-0.5 transition-transform" aria-hidden />
            </Link>
          </Button>
          <Button
            size="lg"
            variant="outline"
            className="h-12 px-6 bg-white/60 dark:bg-white/5 backdrop-blur border-blue-500/20 hover:bg-white/80 hover:border-blue-500/40"
            asChild
          >
            <Link href="/portal/login">
              <Users className="h-5 w-5 mr-2 text-blue-600" aria-hidden />
              {t.home.cta.secondary}
            </Link>
          </Button>
        </div>

        {/* Trust pills — three short reassurances right under the CTAs */}
        <div className="mt-10 flex flex-wrap items-center justify-center gap-x-6 gap-y-3 text-sm">
          {trustPills.map(({ icon: Icon, label }, i) => (
            <div
              key={label}
              className="flex items-center gap-2 text-muted-foreground animate-in fade-in slide-in-from-bottom-3 duration-700"
              style={{ animationDelay: `${100 * i}ms` }}
            >
              <div className="h-6 w-6 rounded-full bg-emerald-500/15 flex items-center justify-center shrink-0">
                <Icon className="h-3.5 w-3.5 text-emerald-600" aria-hidden />
              </div>
              <span className="font-medium">{label}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

// ── Page ─────────────────────────────────────────────────────────────────────
//
// Specialties and Hospitals sections were removed from the home page in
// May 2026 — both have their own dedicated pages (`/specialties` and
// `/hospitals`) reachable via the navbar, and dropping them from the home
// shortens the scroll between the hero and the Aria / final-CTA bands.
// The section components (`SpecialtiesSection`, `HospitalsSection`) are
// intentionally retained in this file as dead code so they can be
// re-mounted with a single line edit if marketing wants them back.
export default function HomePage() {
  return (
    <>
      <HeroSection />
      <StatsSection />
      <WhyRegencySection />
      <CentersOfExcellenceSection />
      <RegionalFirstsSection />
      <AriaTeaserSection />
      <FinalCTASection />
    </>
  );
}
