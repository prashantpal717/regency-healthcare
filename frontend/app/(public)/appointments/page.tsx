"use client";

/**
 * Public /appointments landing page.
 *
 * Not the booking flow itself — that lives on each doctor's profile
 * (`/doctors/[id]`). This page is the marketing pitch + dual CTA:
 *   1. Find a doctor → `/doctors`
 *   2. Sign in / open patient portal → `/portal/...`
 *
 * Layout:
 *   - Hero band with mesh gradient + eyebrow + "Care, scheduled around
 *     your life." headline.
 *   - "Three steps to your appointment" journey row with numbered
 *     cards (Browse → Pick → Confirm).
 *   - Two large action cards (Find Doctor / Patient Portal) with
 *     hover lift + gradient wash.
 */

import Link from "next/link";
import {
  Calendar, Search, User, Sparkles, ArrowRight, CalendarClock,
  CheckCircle2, ShieldCheck,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const JOURNEY_STEPS = [
  { num: "01", icon: Search,        key: "step1" as const },
  { num: "02", icon: CalendarClock, key: "step2" as const },
  { num: "03", icon: CheckCircle2,  key: "step3" as const },
];

export default function AppointmentsPage() {
  const { t, isHindi } = useI18n();
  const token = useAppStore((s) => s.token);
  const j = t.appointments.journey;

  return (
    <div className="relative">
      {/* ─── Hero band ────────────────────────────────────────────────── */}
      <section className="relative overflow-hidden">
        <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-blue-50/30 to-background dark:via-blue-950/20" />
        <div aria-hidden className="absolute -top-32 left-1/3 h-[28rem] w-[28rem] rounded-full bg-blue-500/20 blur-3xl motion-safe:animate-blob" />
        <div aria-hidden className="absolute -top-16 -right-16 h-[26rem] w-[26rem] rounded-full bg-cyan-400/15 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-7s" }} />
        <div
          aria-hidden
          className="absolute inset-0 -z-10 opacity-[0.04] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)]"
        />

        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 sm:pt-24 pb-12 relative text-center">
          {/* Eyebrow */}
          <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/20 bg-blue-500/5 backdrop-blur-sm px-3 py-1 text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-700 dark:text-blue-300 animate-in fade-in slide-in-from-bottom-2 duration-700">
            <Sparkles className="h-3.5 w-3.5" aria-hidden />
            {t.appointments.eyebrow}
          </div>

          {/* Headline */}
          <h1
            className={cn(
              "mt-5 text-balance font-bold tracking-tight leading-[1.1] text-foreground animate-in fade-in slide-in-from-bottom-3 duration-700",
              "text-3xl sm:text-5xl lg:text-6xl",
              isHindi && "font-hindi"
            )}
            style={{ animationDelay: "80ms" }}
          >
            {t.appointments.landingTitle}
          </h1>
          <p
            className={cn(
              "mt-4 max-w-2xl mx-auto text-pretty text-base sm:text-lg text-muted-foreground leading-relaxed animate-in fade-in slide-in-from-bottom-4 duration-700",
              isHindi && "font-hindi"
            )}
            style={{ animationDelay: "160ms" }}
          >
            {t.appointments.landingSubtitle}
          </p>

          {/* Primary CTA pair */}
          <div
            className="mt-8 flex flex-wrap items-center justify-center gap-3 animate-in fade-in slide-in-from-bottom-5 duration-700"
            style={{ animationDelay: "240ms" }}
          >
            <Button size="lg" className="h-12 px-6 shadow-lg shadow-blue-500/20" asChild>
              <Link href="/doctors">
                <Search className="h-5 w-5 mr-2" aria-hidden />
                {t.appointments.findDoctor.cta}
              </Link>
            </Button>
            <Button
              size="lg"
              variant="outline"
              className="h-12 px-6 bg-white/60 dark:bg-white/5 backdrop-blur border-blue-500/20 hover:bg-white/80"
              asChild
            >
              <Link href={token ? "/portal" : "/portal/login"}>
                <User className="h-5 w-5 mr-2 text-blue-600" aria-hidden />
                {token ? t.appointments.portal.ctaLoggedIn : t.appointments.portal.ctaLoggedOut}
              </Link>
            </Button>
          </div>

          {/* Trust micro-line */}
          <div
            className="mt-8 inline-flex items-center gap-2 text-xs text-muted-foreground animate-in fade-in duration-700"
            style={{ animationDelay: "320ms" }}
          >
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" aria-hidden />
            <span>Free cancellation up to 2 hours before · No phone calls needed</span>
          </div>
        </div>
      </section>

      {/* ─── Journey ─────────────────────────────────────────────────── */}
      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 pb-16">
        <div className="text-center mb-10">
          <h2 className={cn(
            "text-2xl sm:text-3xl font-bold tracking-tight",
            isHindi && "font-hindi"
          )}>
            {j.title}
          </h2>
        </div>

        <div className="relative grid sm:grid-cols-3 gap-4 sm:gap-6">
          {/* Connector dash (desktop only) */}
          <div aria-hidden className="hidden sm:block absolute top-12 left-[16%] right-[16%] h-px border-t-2 border-dashed border-blue-500/20 -z-10" />

          {JOURNEY_STEPS.map((step, i) => (
            <div
              key={step.num}
              className="relative animate-in fade-in slide-in-from-bottom-4 duration-700"
              style={{ animationDelay: `${100 * i}ms` }}
            >
              <Card className="group h-full text-center p-6 hover:-translate-y-1 hover:shadow-xl hover:shadow-blue-500/5 hover:border-blue-500/40 transition-all duration-300">
                {/* Step number — large faded background numeral */}
                <span
                  aria-hidden
                  className="absolute top-3 right-4 text-5xl font-extrabold text-blue-500/10 group-hover:text-blue-500/20 transition-colors tabular-nums"
                >
                  {step.num}
                </span>

                {/* Icon chip */}
                <div className="relative h-14 w-14 mx-auto rounded-2xl bg-gradient-to-br from-blue-500/15 to-blue-500/5 ring-1 ring-blue-500/20 flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
                  <step.icon className="h-6 w-6 text-blue-600" aria-hidden />
                </div>

                <h3 className={cn(
                  "font-bold text-base tracking-tight",
                  isHindi && "font-hindi"
                )}>
                  {j[`${step.key}Title`]}
                </h3>
                <p className={cn(
                  "mt-2 text-sm text-muted-foreground leading-relaxed",
                  isHindi && "font-hindi"
                )}>
                  {j[`${step.key}Body`]}
                </p>
              </Card>
            </div>
          ))}
        </div>
      </section>

      {/* ─── Dual action cards ─────────────────────────────────────── */}
      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 pb-20">
        <div className="grid md:grid-cols-2 gap-5">
          {/* Find a doctor */}
          <Link
            href="/doctors"
            className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-2xl"
          >
            <Card className="relative h-full overflow-hidden border-border hover:-translate-y-1 hover:shadow-2xl hover:shadow-blue-500/10 hover:border-blue-500/40 transition-all duration-300">
              <div aria-hidden className="absolute inset-0 bg-gradient-to-br from-blue-500/10 via-blue-500/0 to-cyan-500/10 opacity-60 group-hover:opacity-100 transition-opacity duration-500" />
              <div aria-hidden className="absolute -top-12 -right-12 h-40 w-40 rounded-full bg-blue-500/20 blur-3xl motion-safe:animate-blob" />
              <CardContent className="relative p-7">
                <div className="h-12 w-12 rounded-2xl bg-blue-600 text-white flex items-center justify-center shadow-lg shadow-blue-500/30 mb-5">
                  <Search className="h-6 w-6" aria-hidden />
                </div>
                <h3 className={cn(
                  "text-xl font-bold tracking-tight",
                  isHindi && "font-hindi"
                )}>
                  {t.appointments.findDoctor.title}
                </h3>
                <p className={cn(
                  "mt-2 text-sm text-muted-foreground leading-relaxed",
                  isHindi && "font-hindi"
                )}>
                  {t.appointments.findDoctor.body}
                </p>
                <Button className="mt-5 group/cta" tabIndex={-1}>
                  {t.appointments.findDoctor.cta}
                  <ArrowRight className="h-4 w-4 ml-1.5 group-hover/cta:translate-x-0.5 transition-transform" aria-hidden />
                </Button>
              </CardContent>
            </Card>
          </Link>

          {/* Patient portal */}
          <Link
            href={token ? "/portal" : "/portal/login"}
            className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-2xl"
          >
            <Card className="relative h-full overflow-hidden border-border hover:-translate-y-1 hover:shadow-2xl hover:shadow-emerald-500/10 hover:border-emerald-500/40 transition-all duration-300">
              <div aria-hidden className="absolute inset-0 bg-gradient-to-br from-emerald-500/10 via-emerald-500/0 to-teal-500/10 opacity-60 group-hover:opacity-100 transition-opacity duration-500" />
              <div aria-hidden className="absolute -top-12 -right-12 h-40 w-40 rounded-full bg-emerald-500/20 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-6s" }} />
              <CardContent className="relative p-7">
                <div className="h-12 w-12 rounded-2xl bg-emerald-600 text-white flex items-center justify-center shadow-lg shadow-emerald-500/30 mb-5">
                  <User className="h-6 w-6" aria-hidden />
                </div>
                <h3 className={cn(
                  "text-xl font-bold tracking-tight",
                  isHindi && "font-hindi"
                )}>
                  {t.appointments.portal.title}
                </h3>
                <p className={cn(
                  "mt-2 text-sm text-muted-foreground leading-relaxed",
                  isHindi && "font-hindi"
                )}>
                  {token ? t.appointments.portal.bodyLoggedIn : t.appointments.portal.bodyLoggedOut}
                </p>
                <Button
                  variant="outline"
                  className="mt-5 group/cta border-emerald-500/40 hover:border-emerald-500/60 hover:bg-emerald-500/5"
                  tabIndex={-1}
                >
                  <Calendar className="h-4 w-4 mr-1.5" aria-hidden />
                  {token ? t.appointments.portal.ctaLoggedIn : t.appointments.portal.ctaLoggedOut}
                  <ArrowRight className="h-4 w-4 ml-1.5 group-hover/cta:translate-x-0.5 transition-transform" aria-hidden />
                </Button>
              </CardContent>
            </Card>
          </Link>
        </div>
      </section>
    </div>
  );
}
