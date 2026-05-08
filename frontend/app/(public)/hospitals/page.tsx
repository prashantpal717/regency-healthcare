"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { MapPin, Phone, ChevronRight, Shield, Building2 } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, type HospitalSummary } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const CITY_COLORS: Record<string, string> = {
  Kanpur: "from-blue-500/10 to-blue-500/5",
  Lucknow: "from-purple-500/10 to-purple-500/5",
  Gorakhpur: "from-green-500/10 to-green-500/5",
};

export default function HospitalsPage() {
  const { t, isHindi } = useI18n();

  const { data: hospitals = [], isLoading } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
      {/* Header */}
      <div className="text-center mb-12">
        <h1 className={cn("text-4xl font-bold tracking-tight mb-3", isHindi && "font-hindi")}>
          {t.home.hospitals.title}
        </h1>
        <p className={cn("text-muted-foreground text-lg max-w-2xl mx-auto", isHindi && "font-hindi")}>
          {t.home.hospitals.subtitle}
        </p>
      </div>

      {/* Hospital cards */}
      {isLoading ? (
        <div className="grid gap-6 md:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-72 rounded-2xl" />
          ))}
        </div>
      ) : (
        <div className="grid gap-6 md:grid-cols-3">
          {hospitals.map((hospital: HospitalSummary) => (
            <Link
              key={hospital.id}
              href={`/hospitals/${hospital.id}`}
              className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-2xl"
            >
              <Card className="h-full overflow-hidden hover:shadow-lg hover:border-primary/40 transition-all cursor-pointer">
                {/* City gradient banner */}
                <div className={cn(
                  "h-20 bg-gradient-to-br flex items-center justify-center",
                  CITY_COLORS[hospital.city] ?? "from-primary/10 to-primary/5"
                )}>
                  <Building2 className="h-10 w-10 text-primary/40" aria-hidden />
                </div>

                <CardContent className="p-5 space-y-4">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="font-bold text-lg leading-tight group-hover:text-primary transition-colors">
                        {hospital.name}
                      </h2>
                      {hospital.nabh_accredited && (
                        <Badge variant="success" className="shrink-0 gap-1 text-xs">
                          <Shield className="h-3 w-3" aria-hidden />
                          NABH
                        </Badge>
                      )}
                    </div>
                    <p className="flex items-center gap-1.5 text-sm text-primary font-medium mt-1">
                      <MapPin className="h-3.5 w-3.5" aria-hidden />
                      {hospital.city}
                    </p>
                  </div>

                  <p className="text-sm text-muted-foreground leading-relaxed">
                    {hospital.address}
                  </p>

                  <a
                    href={`tel:${hospital.phone.replace(/-/g, "")}`}
                    onClick={(e) => e.stopPropagation()}
                    className="flex items-center gap-2 text-sm text-foreground hover:text-primary transition-colors"
                  >
                    <Phone className="h-4 w-4 text-primary" aria-hidden />
                    {hospital.phone}
                  </a>

                  <Button
                    variant="outline"
                    className="w-full justify-between group-hover:border-primary/50"
                    tabIndex={-1}
                  >
                    View Details
                    <ChevronRight className="h-4 w-4" aria-hidden />
                  </Button>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
