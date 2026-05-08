"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { specialtiesApi, type Specialty } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export default function SpecialtiesPage() {
  const { t, isHindi } = useI18n();

  const { data: specialties = [], isLoading } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
      {/* Header */}
      <div className="text-center mb-12">
        <h1 className={cn("text-4xl font-bold tracking-tight mb-3", isHindi && "font-hindi")}>
          {t.home.specialties.title}
        </h1>
        <p className={cn("text-muted-foreground text-lg max-w-2xl mx-auto", isHindi && "font-hindi")}>
          {t.home.specialties.subtitle}
        </p>
      </div>

      {/* Grid */}
      {isLoading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-5">
          {Array.from({ length: 20 }).map((_, i) => (
            <Skeleton key={i} className="h-36 rounded-2xl" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-5">
          {specialties.map((spec: Specialty) => (
            <Link
              key={spec.id}
              href={`/doctors?specialty=${encodeURIComponent(spec.name)}`}
              className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-2xl"
            >
              <Card className="h-36 flex flex-col items-center justify-center gap-3 text-center p-4 hover:border-primary/60 hover:shadow-lg transition-all cursor-pointer group-focus-visible:border-primary">
                {/* Icon */}
                <span
                  className="text-4xl leading-none group-hover:scale-110 transition-transform duration-200"
                  role="img"
                  aria-label={spec.name}
                >
                  {spec.icon}
                </span>

                {/* Name */}
                <p className={cn(
                  "text-sm font-semibold leading-tight group-hover:text-primary transition-colors",
                  isHindi && "font-hindi text-xs leading-snug"
                )}>
                  {isHindi ? spec.name_hi : spec.name}
                </p>

                {/* Doctor count */}
                <Badge variant="secondary" className="text-xs gap-1 pointer-events-none">
                  <Users className="h-3 w-3" aria-hidden />
                  {spec.doctor_count} {t.home.stats.doctors}
                </Badge>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
