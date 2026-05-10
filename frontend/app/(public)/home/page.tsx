"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Bot, Calendar, ChevronRight, MapPin, Phone,
  Shield, Star, Stethoscope, Users, Building2, Clock,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { specialtiesApi, hospitalsApi, type Specialty, type HospitalSummary } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

// ── Stats ─────────────────────────────────────────────────────────────────────
const STATS = [
  { icon: Users, value: "50+", labelKey: "doctors" as const },
  { icon: Building2, value: "3", labelKey: "facilities" as const },
  { icon: Clock, value: "25", labelKey: "trust" as const },
  { icon: Stethoscope, value: "20+", labelKey: "specialties" as const },
  { icon: MapPin, value: "3", labelKey: "cities" as const },
  { icon: Shield, value: "✓", labelKey: "nabh" as const },
];

// ── Hero ──────────────────────────────────────────────────────────────────────
function HeroSection() {
  const { t, isHindi } = useI18n();
  const setAriaOpen = useAppStore((s) => s.setAriaOpen);

  const titleLines = t.home.hero.title.split("\n");

  return (
    <section className="relative overflow-hidden bg-gradient-to-br from-primary/5 via-background to-background">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,_var(--tw-gradient-stops))] from-primary/10 via-transparent to-transparent pointer-events-none" aria-hidden />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28 relative">
        <div className="max-w-3xl">
          <Badge variant="outline" className="mb-6 border-primary/30 text-primary bg-primary/5">
            NABH Accredited · AI-Powered Healthcare
          </Badge>

          <h1
            className={cn(
              "text-4xl sm:text-5xl lg:text-6xl font-bold tracking-tight text-foreground mb-6 leading-tight",
              isHindi && "font-hindi"
            )}
          >
            {titleLines.map((line, i) => (
              <span key={i} className={i > 0 ? "block text-primary" : "block"}>
                {line}
              </span>
            ))}
          </h1>

          <p
            className={cn(
              "text-lg sm:text-xl text-muted-foreground mb-8 max-w-2xl leading-relaxed",
              isHindi && "font-hindi"
            )}
          >
            {t.home.hero.subtitle}
          </p>

          <div className="flex flex-wrap gap-3 mb-6">
            <Button size="lg" asChild>
              <Link href="/appointments">
                <Calendar className="h-5 w-5 mr-2" aria-hidden />
                {t.home.hero.cta}
              </Link>
            </Button>
            <Button size="lg" variant="outline" onClick={() => setAriaOpen(true)}>
              <Bot className="h-5 w-5 mr-2" aria-hidden />
              {t.home.hero.secondaryCta}
            </Button>
          </div>

          <p className="text-sm text-muted-foreground flex items-center gap-2">
            <span className="inline-block h-2 w-2 rounded-full bg-red-500 animate-pulse" aria-hidden />
            {t.home.hero.emergency}
          </p>
        </div>
      </div>
    </section>
  );
}

// ── Stats bar ─────────────────────────────────────────────────────────────────
function StatsSection() {
  const { t } = useI18n();

  return (
    <section className="border-y bg-muted/30" aria-label="Key statistics">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-6">
          {STATS.map(({ icon: Icon, value, labelKey }) => (
            <div key={labelKey} className="flex flex-col items-center text-center gap-1">
              <Icon className="h-5 w-5 text-primary mb-1" aria-hidden />
              <span className="text-2xl font-bold text-foreground">{value}</span>
              <span className="text-xs text-muted-foreground">{t.home.stats[labelKey]}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

// ── Specialties ───────────────────────────────────────────────────────────────
function SpecialtiesSection() {
  const { t, isHindi } = useI18n();
  const { data, isLoading } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
      <div className="text-center mb-10">
        <h2
          className={cn(
            "text-3xl font-bold tracking-tight mb-3",
            isHindi && "font-hindi"
          )}
        >
          {t.home.specialties.title}
        </h2>
        <p className={cn("text-muted-foreground", isHindi && "font-hindi")}>
          {t.home.specialties.subtitle}
        </p>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4">
        {isLoading
          ? Array.from({ length: 10 }).map((_, i) => (
              <Skeleton key={i} className="h-28 rounded-xl" />
            ))
          : (data ?? []).map((spec: Specialty) => (
              <Link
                key={spec.id}
                href={`/doctors?specialty=${encodeURIComponent(spec.name)}`}
                className="group"
              >
                <Card className="h-28 flex flex-col items-center justify-center gap-2 text-center p-4 hover:border-primary/50 hover:shadow-md transition-all cursor-pointer">
                  <span className="text-3xl" role="img" aria-label={spec.name}>
                    {spec.icon}
                  </span>
                  <p
                    className={cn(
                      "text-sm font-medium leading-tight group-hover:text-primary transition-colors",
                      isHindi && "font-hindi text-xs"
                    )}
                  >
                    {isHindi ? spec.name_hi : spec.name}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {spec.doctor_count} {t.home.stats.doctors}
                  </p>
                </Card>
              </Link>
            ))}
      </div>

      <div className="text-center mt-8">
        <Button variant="outline" asChild>
          <Link href="/specialties">
            {t.common.viewAll} <ChevronRight className="h-4 w-4 ml-1" aria-hidden />
          </Link>
        </Button>
      </div>
    </section>
  );
}

// ── Hospitals ─────────────────────────────────────────────────────────────────
function HospitalsSection() {
  const { t, isHindi } = useI18n();
  const { data, isLoading } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <section className="bg-muted/20 py-16">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="text-center mb-10">
          <h2
            className={cn(
              "text-3xl font-bold tracking-tight mb-3",
              isHindi && "font-hindi"
            )}
          >
            {t.home.hospitals.title}
          </h2>
          <p className={cn("text-muted-foreground", isHindi && "font-hindi")}>
            {t.home.hospitals.subtitle}
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {isLoading
            ? Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} className="h-80 rounded-xl" />
              ))
            : (data ?? []).map((hospital: HospitalSummary) => (
                <Link key={hospital.id} href={`/hospitals/${hospital.id}`}>
                  <Card className="h-full overflow-hidden hover:shadow-md hover:border-primary/40 transition-all cursor-pointer">
                    {hospital.image_url ? (
                      <div className="relative h-40 w-full overflow-hidden bg-muted">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={hospital.image_url}
                          alt={hospital.name}
                          className="h-full w-full object-cover transition-transform duration-300 hover:scale-105"
                          loading="lazy"
                        />
                      </div>
                    ) : (
                      <div className="h-40 w-full bg-gradient-to-br from-primary/10 to-primary/5 flex items-center justify-center">
                        <Building2 className="h-12 w-12 text-primary/40" aria-hidden />
                      </div>
                    )}
                    <CardContent className="p-6 space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <h3 className="font-semibold text-base leading-tight">
                            {hospital.name}
                          </h3>
                          <p className="text-sm text-muted-foreground flex items-center gap-1 mt-0.5">
                            <MapPin className="h-3.5 w-3.5" aria-hidden />
                            {hospital.city}
                          </p>
                        </div>
                        {hospital.nabh_accredited && (
                          <Badge variant="success" className="shrink-0 text-xs">
                            {t.common.nabh}
                          </Badge>
                        )}
                      </div>

                      <p className="text-xs text-muted-foreground leading-relaxed">
                        {hospital.address}
                      </p>

                      <div className="flex items-center gap-2 pt-1">
                        <a
                          href={`tel:${hospital.phone.replace(/-/g, "")}`}
                          onClick={(e) => e.stopPropagation()}
                          className="flex items-center gap-1.5 text-xs text-primary hover:underline"
                        >
                          <Phone className="h-3.5 w-3.5" aria-hidden />
                          {hospital.phone}
                        </a>
                      </div>
                    </CardContent>
                  </Card>
                </Link>
              ))}
        </div>
      </div>
    </section>
  );
}

// ── Aria teaser ───────────────────────────────────────────────────────────────
function AriaTeaserSection() {
  const { t, isHindi } = useI18n();
  const setAriaOpen = useAppStore((s) => s.setAriaOpen);

  return (
    <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
      <div className="rounded-2xl bg-gradient-to-r from-primary to-primary/80 text-primary-foreground p-8 sm:p-12 text-center">
        <div className="h-16 w-16 rounded-full bg-white/20 flex items-center justify-center mx-auto mb-6">
          <Bot className="h-8 w-8" aria-hidden />
        </div>

        <h2
          className={cn(
            "text-3xl font-bold mb-3",
            isHindi && "font-hindi"
          )}
        >
          {t.home.aria.title}
        </h2>
        <p className={cn("text-primary-foreground/80 mb-2 text-lg", isHindi && "font-hindi")}>
          {t.home.aria.subtitle}
        </p>
        <p
          className={cn(
            "text-primary-foreground/70 mb-8 max-w-lg mx-auto",
            isHindi && "font-hindi"
          )}
        >
          {t.home.aria.description}
        </p>

        <div className="flex flex-wrap gap-3 justify-center">
          <Button
            size="lg"
            variant="secondary"
            className="bg-white text-primary hover:bg-white/90"
            onClick={() => setAriaOpen(true)}
          >
            <Bot className="h-5 w-5 mr-2" aria-hidden />
            {t.home.hero.secondaryCta}
          </Button>
          <Button
            size="lg"
            variant="outline"
            className="border-white/50 text-white hover:bg-white/10 hover:text-white"
            asChild
          >
            <Link href="/appointments">
              <Calendar className="h-5 w-5 mr-2" aria-hidden />
              {t.common.bookNow}
            </Link>
          </Button>
        </div>
      </div>
    </section>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function HomePage() {
  return (
    <>
      <HeroSection />
      <StatsSection />
      <SpecialtiesSection />
      <HospitalsSection />
      <AriaTeaserSection />
    </>
  );
}
