"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  MapPin, Phone, Mail, ChevronLeft, Shield,
  Bed, HeartPulse, Stethoscope, AlertTriangle, ExternalLink,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, doctorsApi } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { DoctorCard } from "@/components/doctors/DoctorCard";
import { cn } from "@/lib/utils";

export default function HospitalDetailPage() {
  const { t, isHindi } = useI18n();
  const { id } = useParams<{ id: string }>();

  const { data: hospital, isLoading: hLoading, isError } = useQuery({
    queryKey: ["hospital", id],
    queryFn: () => hospitalsApi.get(id),
    staleTime: 5 * 60_000,
  });

  const { data: doctors = [], isLoading: dLoading } = useQuery({
    queryKey: ["doctors", "", "", hospital?.city ?? ""],
    queryFn: () => doctorsApi.list({ city: hospital!.city }),
    enabled: !!hospital?.city,
    staleTime: 30_000,
  });

  if (hLoading) {
    return (
      <div className="max-w-5xl mx-auto px-4 py-10 space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-48 rounded-2xl" />
        <Skeleton className="h-96 rounded-2xl" />
      </div>
    );
  }

  if (isError || !hospital) {
    return (
      <div className="max-w-5xl mx-auto px-4 py-16 text-center">
        <p className="text-destructive">{t.errors.notFound}</p>
        <Button variant="link" asChild className="mt-2">
          <Link href="/hospitals">
            <ChevronLeft className="h-4 w-4 mr-1" aria-hidden />
            Back to Hospitals
          </Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      {/* Back */}
      <Button variant="ghost" size="sm" className="mb-6 -ml-2 gap-1" asChild>
        <Link href="/hospitals">
          <ChevronLeft className="h-4 w-4" aria-hidden />
          {t.common.back}
        </Link>
      </Button>

      {/* Hero card */}
      <Card className="mb-6 overflow-hidden">
        <div className="h-24 bg-gradient-to-r from-primary/20 to-primary/5" />
        <CardContent className="p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold">{hospital.name}</h1>
              <p className="flex items-center gap-1.5 text-primary font-medium mt-1">
                <MapPin className="h-4 w-4" aria-hidden />
                {hospital.city}
              </p>
            </div>
            {hospital.nabh_accredited && (
              <Badge variant="success" className="gap-1.5 text-sm px-3 py-1">
                <Shield className="h-4 w-4" aria-hidden />
                {t.common.nabh}
              </Badge>
            )}
          </div>

          <p className="text-muted-foreground mt-3">{hospital.address}</p>

          {/* Contact info */}
          <div className="flex flex-wrap gap-4 mt-4 pt-4 border-t">
            <a
              href={`tel:${hospital.phone.replace(/-/g, "")}`}
              className="flex items-center gap-2 text-sm hover:text-primary transition-colors"
            >
              <Phone className="h-4 w-4 text-primary" aria-hidden />
              {hospital.phone}
            </a>
            {hospital.emergency_phone && (
              <a
                href={`tel:${hospital.emergency_phone.replace(/-/g, "")}`}
                className="flex items-center gap-2 text-sm text-red-600 hover:text-red-700 transition-colors font-medium"
              >
                <AlertTriangle className="h-4 w-4" aria-hidden />
                Emergency: {hospital.emergency_phone}
              </a>
            )}
            {hospital.lat && hospital.lng && (
              <a
                href={`https://maps.google.com/?q=${hospital.lat},${hospital.lng}`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground transition-colors"
              >
                <ExternalLink className="h-4 w-4" aria-hidden />
                Open in Maps
              </a>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Stats row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-6">
        {[
          { icon: Bed, label: "Total Beds", value: hospital.total_beds ?? "—" },
          { icon: HeartPulse, label: "ICU Beds", value: hospital.icu_beds ?? "—" },
          { icon: Stethoscope, label: "Specialties", value: hospital.specialties?.length ?? "—" },
          { icon: Shield, label: "Accreditation", value: hospital.nabh_accredited ? "NABH" : "—" },
        ].map(({ icon: Icon, label, value }) => (
          <Card key={label}>
            <CardContent className="p-4 flex flex-col items-center text-center gap-1">
              <Icon className="h-5 w-5 text-primary mb-1" aria-hidden />
              <span className="text-2xl font-bold">{value}</span>
              <span className="text-xs text-muted-foreground">{label}</span>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Specialties offered */}
      {hospital.specialties && hospital.specialties.length > 0 && (
        <Card className="mb-6">
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex items-center gap-2">
              <Stethoscope className="h-4 w-4 text-primary" aria-hidden />
              Available Specialties
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap gap-2">
              {hospital.specialties.map((spec) => (
                <Link
                  key={spec}
                  href={`/doctors?specialty=${encodeURIComponent(spec)}&city=${encodeURIComponent(hospital.city)}`}
                >
                  <Badge
                    variant="outline"
                    className="hover:bg-primary hover:text-primary-foreground hover:border-primary transition-colors cursor-pointer"
                  >
                    {spec}
                  </Badge>
                </Link>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Doctors at this facility */}
      <div>
        <h2 className={cn("text-xl font-bold mb-4", isHindi && "font-hindi")}>
          Doctors in {hospital.city}
        </h2>
        {dLoading ? (
          <div className="grid gap-4 md:grid-cols-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-52 rounded-xl" />
            ))}
          </div>
        ) : doctors.length === 0 ? (
          <p className="text-muted-foreground">{t.common.notFound}</p>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {doctors.slice(0, 6).map((doc) => (
              <DoctorCard key={doc.id} doctor={doc} />
            ))}
          </div>
        )}
        {doctors.length > 6 && (
          <div className="text-center mt-4">
            <Button variant="outline" asChild>
              <Link href={`/doctors?city=${encodeURIComponent(hospital.city)}`}>
                View all {doctors.length} doctors in {hospital.city}
              </Link>
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
