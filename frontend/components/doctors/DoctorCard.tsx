"use client";

import Link from "next/link";
import { Star, Clock, MapPin, Languages, IndianRupee } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { useI18n } from "@/lib/hooks/useI18n";
import type { DoctorCard as DoctorCardType } from "@/lib/api";

interface Props {
  doctor: DoctorCardType;
}

export function DoctorCard({ doctor }: Props) {
  const { t, isHindi } = useI18n();

  const initials = doctor.name
    .split(" ")
    .map((n) => n[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <Card className="hover:shadow-md hover:border-primary/40 transition-all">
      <CardContent className="p-5">
        <div className="flex gap-4">
          {/* Avatar */}
          <Avatar className="h-16 w-16 shrink-0 rounded-xl">
            {doctor.image_url && (
              <AvatarImage src={doctor.image_url} alt={doctor.name} />
            )}
            <AvatarFallback className="rounded-xl bg-primary/10 text-primary font-semibold text-lg">
              {initials}
            </AvatarFallback>
          </Avatar>

          {/* Info */}
          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div>
                <h3 className="font-semibold text-base leading-tight">{doctor.name}</h3>
                <p className="text-sm text-primary font-medium mt-0.5">
                  {isHindi ? doctor.specialty_hi : doctor.specialty}
                </p>
              </div>
              <div className="flex items-center gap-1 text-amber-500 shrink-0">
                <Star className="h-4 w-4 fill-amber-400" aria-hidden />
                <span className="font-semibold text-sm text-foreground">{doctor.rating}</span>
                <span className="text-xs text-muted-foreground">({doctor.review_count})</span>
              </div>
            </div>

            {/* Meta pills */}
            <div className="flex flex-wrap gap-2 mt-2.5">
              <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                <Clock className="h-3.5 w-3.5" aria-hidden />
                {doctor.experience_years} {t.common.years} {t.doctors.experience}
              </span>
              <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                <MapPin className="h-3.5 w-3.5" aria-hidden />
                {doctor.hospital}, {doctor.city}
              </span>
              {doctor.languages.length > 0 && (
                <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                  <Languages className="h-3.5 w-3.5" aria-hidden />
                  {doctor.languages.join(", ")}
                </span>
              )}
            </div>

            {/* Available days */}
            {doctor.available_days.length > 0 && (
              <div className="flex flex-wrap gap-1 mt-2">
                {doctor.available_days.map((day) => (
                  <Badge key={day} variant="secondary" className="text-xs px-2 py-0">
                    {day}
                  </Badge>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Footer: fee + actions */}
        <div className="flex items-center justify-between mt-4 pt-3 border-t gap-2 flex-wrap">
          <div className="flex items-center gap-1 text-sm font-semibold">
            <IndianRupee className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
            {doctor.consultation_fee}
            <span className="text-xs text-muted-foreground font-normal ml-1">
              {t.common.perVisit}
            </span>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" asChild>
              <Link href={`/doctors/${doctor.id}`}>{t.doctors.viewProfile}</Link>
            </Button>
            <Button size="sm" asChild>
              <Link href={`/doctors/${doctor.id}#book`}>{t.doctors.bookAppointment}</Link>
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
