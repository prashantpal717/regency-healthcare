"use client";

/**
 * Hospitals network page.
 *
 * Layout:
 *   1. Hero band — animated mesh gradient, eyebrow + title + subtitle,
 *      "X total beds across the network" pill row.
 *   2. Hospital cards — one large card per facility with a city-themed
 *      gradient banner, NABH badge, key stats grid (beds, ICU, year),
 *      address, main phone, emergency phone, and a "View details" CTA.
 *
 * Each card lifts + glows on hover, stagger-enters on mount, and shimmers
 * a soft white sweep across the gradient banner. Pure CSS motion via the
 * `animate-blob` / `animate-in slide-in-from-bottom-*` keyframes that
 * already power the home page — no new dependencies.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  MapPin, Phone, ArrowRight, Shield, Building2, Bed, Activity,
  Siren, Sparkles, Calendar,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, type HospitalSummary } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

// Each city gets its own colour palette so the three cards read as a
// network of distinct facilities rather than three copies of the same
// hospital card.
const CITY_THEME: Record<string, {
  banner: string;
  ring: string;
  accent: string;
  pillBg: string;
}> = {
  Kanpur:    { banner: "from-blue-500 via-blue-600 to-indigo-600",       ring: "hover:ring-blue-500/40",   accent: "text-blue-700",   pillBg: "bg-blue-500/10"   },
  Lucknow:   { banner: "from-purple-500 via-fuchsia-500 to-pink-500",    ring: "hover:ring-fuchsia-500/40", accent: "text-fuchsia-700", pillBg: "bg-fuchsia-500/10" },
  Gorakhpur: { banner: "from-emerald-500 via-teal-500 to-cyan-500",      ring: "hover:ring-emerald-500/40", accent: "text-emerald-700", pillBg: "bg-emerald-500/10" },
};
const DEFAULT_THEME = CITY_THEME.Kanpur;

export default function HospitalsPage() {
  const { t, isHindi } = useI18n();

  const { data: hospitals = [], isLoading } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  const totalBeds = hospitals.reduce((sum, h) => sum + (h.total_beds ?? 0), 0);
  const totalIcuBeds = hospitals.reduce((sum, h) => sum + (h.icu_beds ?? 0), 0);

  return (
    <div className="relative">
      {/* ─── Hero band ──────────────────────────────────────────────── */}
      <section className="relative overflow-hidden">
        <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-blue-50/30 to-background dark:via-blue-950/20" />
        <div aria-hidden className="absolute -top-32 -right-24 h-[28rem] w-[28rem] rounded-full bg-blue-500/20 blur-3xl motion-safe:animate-blob" />
        <div aria-hidden className="absolute -bottom-20 -left-24 h-[26rem] w-[26rem] rounded-full bg-cyan-400/15 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-10s" }} />
        <div
          aria-hidden
          className="absolute inset-0 -z-10 opacity-[0.04] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)]"
        />

        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 sm:pt-24 pb-12 relative">
          <div className="max-w-3xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/20 bg-blue-500/5 backdrop-blur-sm px-3 py-1 text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-700 dark:text-blue-300 animate-in fade-in slide-in-from-bottom-2 duration-700">
              <Sparkles className="h-3.5 w-3.5" aria-hidden />
              {t.hospitalsPage.eyebrow}
            </div>

            <h1
              className={cn(
                "mt-5 text-balance font-bold tracking-tight leading-[1.1] text-foreground animate-in fade-in slide-in-from-bottom-3 duration-700",
                "text-3xl sm:text-5xl lg:text-6xl",
                isHindi && "font-hindi"
              )}
              style={{ animationDelay: "80ms" }}
            >
              {t.hospitalsPage.title}
            </h1>

            <p
              className={cn(
                "mt-4 max-w-2xl text-pretty text-base sm:text-lg text-muted-foreground leading-relaxed animate-in fade-in slide-in-from-bottom-4 duration-700",
                isHindi && "font-hindi"
              )}
              style={{ animationDelay: "160ms" }}
            >
              {t.hospitalsPage.subtitle}
            </p>

            {/* Stat pills */}
            <div
              className="mt-8 flex flex-wrap gap-3 animate-in fade-in slide-in-from-bottom-5 duration-700"
              style={{ animationDelay: "240ms" }}
            >
              <StatPill icon={Building2} value={hospitals.length || 3} label="Hospitals" loading={isLoading} />
              <StatPill icon={Bed} value={totalBeds || 0} label={t.hospitalsPage.bedsLabel} loading={isLoading} />
              <StatPill icon={Activity} value={totalIcuBeds || 0} label={t.hospitalsPage.icuLabel} loading={isLoading} />
              <StatPill icon={Shield} value={hospitals.filter(h => h.nabh_accredited).length || 3} label={t.hospitalsPage.nabhLabel} loading={isLoading} />
            </div>
          </div>
        </div>
      </section>

      {/* ─── Hospital cards ─────────────────────────────────────────── */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-20">
        {isLoading ? (
          <div className="grid gap-6 md:grid-cols-3">
            {Array.from({ length: 3 }).map((_, i) => (
              <Skeleton key={i} className="h-[28rem] rounded-2xl" />
            ))}
          </div>
        ) : (
          <div className="grid gap-6 md:grid-cols-3">
            {hospitals.map((hospital: HospitalSummary, i) => {
              const theme = CITY_THEME[hospital.city] ?? DEFAULT_THEME;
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
                    {/* City-themed banner */}
                    <div className={cn(
                      "relative h-32 overflow-hidden bg-gradient-to-br text-white",
                      theme.banner,
                    )}>
                      {/* Drifting orb on the banner */}
                      <div
                        aria-hidden
                        className="absolute -top-12 -right-12 h-40 w-40 rounded-full bg-white/15 blur-2xl motion-safe:animate-blob"
                      />
                      {/* Shimmer sweep on hover */}
                      <div
                        aria-hidden
                        className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/30 to-transparent"
                      />
                      {/* Building glyph + city label */}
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

                    {/* Body */}
                    <div className="flex flex-col flex-1 p-5 gap-4">
                      {/* Title + NABH */}
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <h2 className={cn(
                            "font-bold text-lg leading-tight tracking-tight group-hover:text-blue-700 transition-colors",
                            isHindi && "font-hindi",
                          )}>
                            {hospital.name}
                          </h2>
                          {hospital.nabh_accredited && (
                            <Badge variant="success" className="shrink-0 gap-1 text-[10px] font-semibold">
                              <Shield className="h-3 w-3" aria-hidden />
                              NABH
                            </Badge>
                          )}
                        </div>
                      </div>

                      {/* Mini stats grid */}
                      <div className="grid grid-cols-2 gap-2">
                        <Stat icon={Bed} value={hospital.total_beds} label={t.hospitalsPage.bedsLabel} pillBg={theme.pillBg} accent={theme.accent} />
                        <Stat icon={Activity} value={hospital.icu_beds} label={t.hospitalsPage.icuLabel} pillBg={theme.pillBg} accent={theme.accent} />
                      </div>

                      {/* Address */}
                      <p className="text-xs text-muted-foreground leading-relaxed line-clamp-2 flex-1">
                        {hospital.address}
                      </p>

                      {/* Phones */}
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
                      <Button
                        variant="outline"
                        className="w-full justify-between group-hover:border-blue-500/50 group-hover:bg-blue-500/5 transition-colors"
                        tabIndex={-1}
                      >
                        {t.hospitalsPage.viewDetails}
                        <ArrowRight className="h-4 w-4 group-hover:translate-x-0.5 transition-transform" aria-hidden />
                      </Button>
                    </div>
                  </Card>
                </Link>
              );
            })}
          </div>
        )}

        {/* Closing CTA */}
        <div className="mt-14 text-center">
          <p className="text-sm text-muted-foreground mb-4">
            Ready to consult one of our specialists?
          </p>
          <Button size="lg" className="h-12 px-6 shadow-lg shadow-blue-500/20" asChild>
            <Link href="/doctors">
              <Calendar className="h-4 w-4 mr-2" aria-hidden />
              Find a doctor near you
            </Link>
          </Button>
        </div>
      </section>
    </div>
  );
}

// ── Helpers ────────────────────────────────────────────────────────────────

function StatPill({
  icon: Icon, value, label, loading,
}: { icon: React.ElementType; value: number; label: string; loading: boolean }) {
  return (
    <div className="flex items-center gap-2.5 rounded-full border border-blue-500/15 bg-white/70 dark:bg-white/5 backdrop-blur-sm px-4 py-2 shadow-sm">
      <div className="h-7 w-7 rounded-full bg-blue-500/15 flex items-center justify-center">
        <Icon className="h-3.5 w-3.5 text-blue-600" aria-hidden />
      </div>
      <span className="text-sm font-bold tabular-nums">{loading ? "—" : value}</span>
      <span className="text-xs text-muted-foreground font-medium uppercase tracking-wide">{label}</span>
    </div>
  );
}

function Stat({
  icon: Icon, value, label, pillBg, accent,
}: { icon: React.ElementType; value: number; label: string; pillBg: string; accent: string }) {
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
