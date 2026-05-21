"use client";

/**
 * Marketing home page.
 *
 * Sections (top → bottom):
 *   1. Hero          — mesh-gradient backdrop, primary + secondary CTA, trust strip.
 *   2. Stats         — six headline numbers across NABH/doctors/cities.
 *   3. Why Regency   — four feature cards explaining the platform's promise.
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
  MessageCircle, SendHorizonal,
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
import { cn } from "@/lib/utils";

/**
 * Stat tile definitions.
 *
 * `target` drives the count-up animation; non-numeric stats (e.g. the NABH
 * "✓") use `target: null` to skip the count and play a stamp animation
 * instead. `suffix` is appended verbatim once the count completes — used
 * for "+" markers without affecting the easing.
 */
const STATS = [
  { icon: Users,       target: 50,   suffix: "+", labelKey: "doctors"     as const },
  { icon: Building2,   target: 3,    suffix: "",  labelKey: "facilities"  as const },
  { icon: Clock,       target: 25,   suffix: "",  labelKey: "trust"       as const },
  { icon: Stethoscope, target: 20,   suffix: "+", labelKey: "specialties" as const },
  { icon: MapPin,      target: 3,    suffix: "",  labelKey: "cities"      as const },
  { icon: Shield,      target: null, suffix: "",  labelKey: "nabh"        as const },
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

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-20 sm:pt-28 lg:pt-32 pb-16 sm:pb-24 relative">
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
            <Button size="lg" className="h-12 px-6 text-base shadow-lg shadow-blue-500/20 hover:shadow-blue-500/30 transition-shadow" asChild>
              <Link href="/appointments">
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

        {/* Floating "Aria" preview card — visible from md+ */}
        <div
          aria-hidden
          className="hidden lg:block absolute right-8 top-32 w-72 rounded-2xl border border-blue-500/20 bg-white/70 dark:bg-white/5 backdrop-blur-xl p-4 shadow-2xl shadow-blue-500/10 animate-float"
        >
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-blue-500 to-cyan-400 flex items-center justify-center shadow-lg shadow-blue-500/30">
              <Sparkles className="h-4 w-4 text-white" />
            </div>
            <div>
              <p className="text-xs font-semibold">Aria · AI Triage</p>
              <p className="text-[10px] text-muted-foreground">Online · responds in seconds</p>
            </div>
          </div>
          <div className="mt-3 rounded-xl bg-blue-500/10 px-3 py-2 text-xs leading-relaxed">
            "I have chest pain since morning..."
          </div>
          <div className="mt-2 rounded-xl bg-muted/60 px-3 py-2 text-xs leading-relaxed">
            <span className="font-semibold text-blue-700">→ Cardiology</span> · 3 doctors available today.
          </div>
        </div>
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
  ref: React.RefObject<T>,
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

// ── Why Regency ──────────────────────────────────────────────────────────────
function WhyRegencySection() {
  const { t, isHindi } = useI18n();
  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28">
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
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28">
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
  user:      { en: string; hi: string };
  shortLabel:{ en: string; hi: string };
  icon:      React.ElementType;
  specialty: { en: string; hi: string };
  count:     number;
  pillBg:    string;
  pillRing:  string;
}

const ARIA_SCENES: AriaScene[] = [
  {
    user:       { en: "I have chest pain since morning",          hi: "सुबह से सीने में दर्द है" },
    shortLabel: { en: "Chest pain",                                hi: "सीने में दर्द" },
    icon: HeartPulse,
    specialty:  { en: "Cardiology",                                hi: "हृदय रोग" },
    count: 3,
    pillBg:   "bg-rose-500/25",
    pillRing: "ring-rose-200/40",
  },
  {
    user:       { en: "Severe headache for two days",              hi: "दो दिनों से तेज़ सिरदर्द" },
    shortLabel: { en: "Headache",                                  hi: "सिरदर्द" },
    icon: Brain,
    specialty:  { en: "Neurology",                                 hi: "तंत्रिका विज्ञान" },
    count: 2,
    pillBg:   "bg-fuchsia-500/25",
    pillRing: "ring-fuchsia-200/40",
  },
  {
    user:       { en: "Lower back pain for three days",            hi: "तीन दिनों से कमर दर्द" },
    shortLabel: { en: "Back pain",                                 hi: "कमर दर्द" },
    icon: Bone,
    specialty:  { en: "Orthopedics",                               hi: "हड्डी रोग" },
    count: 4,
    pillBg:   "bg-amber-500/25",
    pillRing: "ring-amber-200/40",
  },
  {
    user:       { en: "Fever and cough for a week",                hi: "एक हफ्ते से बुखार और खांसी" },
    shortLabel: { en: "Fever",                                     hi: "बुखार" },
    icon: Activity,
    specialty:  { en: "General Medicine",                          hi: "सामान्य चिकित्सा" },
    count: 5,
    pillBg:   "bg-cyan-500/25",
    pillRing: "ring-cyan-200/40",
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
      {/* Card header — Aria avatar + live status */}
      <div className="flex items-center gap-3 px-5 py-4 border-b border-white/10">
        <div className="relative h-10 w-10 rounded-2xl bg-gradient-to-br from-cyan-300 to-blue-500 flex items-center justify-center ring-1 ring-white/30 shadow-lg shadow-cyan-500/40">
          <Sparkles className="h-5 w-5 text-white motion-safe:animate-float" aria-hidden />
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
            className="self-start max-w-[90%] rounded-2xl rounded-bl-md bg-white/15 backdrop-blur px-4 py-3 ring-1 ring-white/10 animate-in fade-in slide-in-from-bottom-2 duration-500"
          >
            <div className={cn(
              "inline-flex items-center gap-2 rounded-full px-3 py-1 ring-1 text-white text-sm font-semibold",
              scene.pillBg, scene.pillRing,
            )}>
              <scene.icon className="h-4 w-4" aria-hidden />
              <span>→ {specialty}</span>
            </div>
            <p className="text-xs text-white/85 mt-2 leading-relaxed">
              <span className="tabular-nums font-bold text-white">{scene.count}</span>{" "}
              {t.home.aria.doctorsAvailable}
            </p>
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
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-20 sm:pb-28">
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

            {/* CTAs */}
            <div
              className="mt-7 flex flex-wrap gap-3 justify-center lg:justify-start animate-in fade-in slide-in-from-bottom-5 duration-700"
              style={{ animationDelay: "320ms" }}
            >
              <Button
                size="lg"
                variant="secondary"
                className="h-12 px-6 bg-white text-blue-700 hover:bg-white/95 shadow-xl shadow-blue-900/30 group/cta"
                onClick={() => setAriaOpen(true)}
              >
                <Sparkles className="h-5 w-5 mr-2 group-hover/cta:rotate-12 transition-transform" aria-hidden />
                {t.home.aria.ctaPrimary}
              </Button>
              <Button
                size="lg"
                variant="outline"
                className="h-12 px-6 border-white/40 text-white bg-white/10 hover:bg-white/20 hover:text-white backdrop-blur"
                asChild
              >
                <Link href="/appointments">
                  <Calendar className="h-5 w-5 mr-2" aria-hidden />
                  {t.home.aria.ctaSecondary}
                </Link>
              </Button>
            </div>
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
export default function HomePage() {
  return (
    <>
      <HeroSection />
      <StatsSection />
      <WhyRegencySection />
      <SpecialtiesSection />
      <HospitalsSection />
      <AriaTeaserSection />
      <FinalCTASection />
    </>
  );
}
