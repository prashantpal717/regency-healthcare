"use client";

/**
 * Specialties browse page.
 *
 * Layout (top → bottom):
 *   1. Hero band — mesh-gradient backdrop, eyebrow + title + subtitle,
 *      three live stat chips (specialty count / doctor count / sites).
 *   2. Grid — every specialty as a card with tinted gradient wash, scaled
 *      emoji icon and a "View specialists" hover affordance.
 *   3. CTA strip — single button to jump to the doctor directory.
 *
 * Motion uses the same vocabulary as the home page:
 *   - `animate-blob` for the hero's drifting background orbs
 *   - `animate-in fade-in slide-in-from-bottom-*` for cards, staggered
 *      with cascading `animationDelay`
 *   - `motion-safe:` prefix on the heaviest effects so reduced-motion
 *     users get a static page
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Sparkles, Users, Building2, Stethoscope } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { specialtiesApi, hospitalsApi, type Specialty } from "@/lib/api";
import {
  SpecialtyIconChip, getSpecialtyTheme,
} from "@/components/specialty/SpecialtyIcon";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export default function SpecialtiesPage() {
  const { t, isHindi } = useI18n();

  const { data: specialties = [], isLoading } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  const { data: hospitals = [] } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  // Total doctors across all specialties — recomputed cheaply on each render
  // since `specialties` is at most ~20 items.
  const totalDoctors = specialties.reduce((sum, s) => sum + (s.doctor_count ?? 0), 0);

  return (
    <div className="relative">
      {/* ─── Hero band ────────────────────────────────────────────────── */}
      <section className="relative overflow-hidden">
        {/* Mesh-gradient backdrop */}
        <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-blue-50/30 to-background dark:via-blue-950/20" />
        <div aria-hidden className="absolute -top-32 -left-24 h-[28rem] w-[28rem] rounded-full bg-blue-500/20 blur-3xl motion-safe:animate-blob" />
        <div aria-hidden className="absolute -top-16 right-0 h-[26rem] w-[26rem] rounded-full bg-cyan-400/15 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-8s" }} />
        <div
          aria-hidden
          className="absolute inset-0 -z-10 opacity-[0.04] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)]"
        />

        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 sm:pt-24 pb-12 relative">
          <div className="max-w-3xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/20 bg-blue-500/5 backdrop-blur-sm px-3 py-1 text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-700 dark:text-blue-300 animate-in fade-in slide-in-from-bottom-2 duration-700">
              <Sparkles className="h-3.5 w-3.5" aria-hidden />
              {t.specialtiesPage.eyebrow}
            </div>

            <h1
              className={cn(
                "mt-5 text-balance font-bold tracking-tight leading-[1.1] text-foreground animate-in fade-in slide-in-from-bottom-3 duration-700",
                "text-3xl sm:text-5xl lg:text-6xl",
                isHindi && "font-hindi"
              )}
              style={{ animationDelay: "80ms" }}
            >
              {t.specialtiesPage.title}
            </h1>

            <p
              className={cn(
                "mt-4 max-w-2xl text-pretty text-base sm:text-lg text-muted-foreground leading-relaxed animate-in fade-in slide-in-from-bottom-4 duration-700",
                isHindi && "font-hindi"
              )}
              style={{ animationDelay: "160ms" }}
            >
              {t.specialtiesPage.subtitle}
            </p>

            {/* Live stat chips */}
            <div
              className="mt-8 flex flex-wrap gap-3 animate-in fade-in slide-in-from-bottom-5 duration-700"
              style={{ animationDelay: "240ms" }}
            >
              <StatChip
                icon={Stethoscope}
                value={specialties.length || 20}
                label={t.specialtiesPage.statSpecialties}
                isLoading={isLoading}
              />
              <StatChip
                icon={Users}
                value={totalDoctors || 50}
                label={t.specialtiesPage.statDoctors}
                isLoading={isLoading}
                plus
              />
              <StatChip
                icon={Building2}
                value={hospitals.length || 7}
                label={t.specialtiesPage.statHospitals}
                isLoading={false}
              />
            </div>
          </div>
        </div>
      </section>

      {/* ─── Specialties grid ─────────────────────────────────────────── */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-16 sm:pb-20">
        {isLoading ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4 sm:gap-5">
            {Array.from({ length: 12 }).map((_, i) => (
              <Skeleton key={i} className="h-48 rounded-2xl" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4 sm:gap-5">
            {specialties.map((spec: Specialty, i) => {
              const theme = getSpecialtyTheme(spec.name);
              return (
                <Link
                  key={spec.id}
                  href={`/doctors?specialty=${encodeURIComponent(spec.name)}`}
                  className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-2xl animate-in fade-in slide-in-from-bottom-4 duration-700"
                  style={{ animationDelay: `${40 * i}ms` }}
                >
                  <Card
                    className={cn(
                      "relative h-48 overflow-hidden flex flex-col items-center justify-center gap-3 text-center p-5",
                      "border-border bg-card transition-all duration-300",
                      "hover:-translate-y-1.5 hover:shadow-xl hover:ring-2",
                      theme.ring, theme.glow,
                    )}
                  >
                    {/* Tinted gradient wash — intensifies on hover */}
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
                    {/* Floating sparkle that appears on hover */}
                    <Sparkles
                      aria-hidden
                      className={cn(
                        "absolute top-3 right-3 h-3 w-3 opacity-0 group-hover:opacity-100",
                        "group-hover:motion-safe:animate-float transition-opacity duration-500",
                        theme.fg,
                      )}
                    />

                    {/* Icon chip — anatomically correct + colour-themed */}
                    <SpecialtyIconChip name={spec.name} size="md" className="relative z-10" />

                    {/* Name */}
                    <p
                      className={cn(
                        "relative text-sm font-bold leading-tight text-foreground transition-colors",
                        `group-hover:${theme.fg}`,
                        isHindi && "font-hindi text-xs",
                      )}
                    >
                      {isHindi ? spec.name_hi : spec.name}
                    </p>

                    {/* Doctor count badge */}
                    <Badge variant="secondary" className="relative text-[10px] gap-1 pointer-events-none">
                      <Users className="h-2.5 w-2.5" aria-hidden />
                      {spec.doctor_count} {t.home.stats.doctors}
                    </Badge>
                  </Card>
                </Link>
              );
            })}
          </div>
        )}

        {/* CTA */}
        <div className="mt-14 flex justify-center">
          <Button size="lg" className="h-12 px-6 shadow-lg shadow-blue-500/20" asChild>
            <Link href="/doctors">
              {t.specialtiesPage.browseDoctors}
              <ArrowRight className="h-4 w-4 ml-2" aria-hidden />
            </Link>
          </Button>
        </div>
      </section>
    </div>
  );
}

// ── Helpers ────────────────────────────────────────────────────────────────

function StatChip({
  icon: Icon, value, label, isLoading, plus = false,
}: {
  icon: React.ElementType;
  value: number;
  label: string;
  isLoading: boolean;
  plus?: boolean;
}) {
  return (
    <div className="flex items-center gap-2.5 rounded-full border border-blue-500/15 bg-white/70 dark:bg-white/5 backdrop-blur-sm px-4 py-2 shadow-sm">
      <div className="h-7 w-7 rounded-full bg-blue-500/15 flex items-center justify-center">
        <Icon className="h-3.5 w-3.5 text-blue-600" aria-hidden />
      </div>
      <span className="text-sm font-bold tabular-nums">
        {isLoading ? "—" : value}{plus && !isLoading ? "+" : ""}
      </span>
      <span className="text-xs text-muted-foreground font-medium uppercase tracking-wide">
        {label}
      </span>
    </div>
  );
}
