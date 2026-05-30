"use client";

/**
 * Doctor result card — used in the /doctors directory grid.
 *
 * Visual rhythm mirrors the public-site cards: rounded-2xl, hover lift,
 * diagonal shimmer sweep, blue/cyan tint wash, and a footer that splits
 * "consultation fee" from the two CTAs. Avatar is a generated initials
 * tile with a brand gradient so the card looks polished even when the
 * doctor has no photo (which is true for all seed data right now).
 */

import Link from "next/link";
import {
  Star, Clock, MapPin, Languages, IndianRupee, ArrowRight, BadgeCheck,
} from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import type { DoctorCard as DoctorCardType } from "@/lib/api";

interface Props {
  doctor: DoctorCardType;
  /** Optional index — used to cascade the entrance animation. */
  index?: number;
}

export function DoctorCard({ doctor, index = 0 }: Props) {
  const { t, isHindi } = useI18n();
  // "Book Appointment" routes to the doctor's profile page, which
  // hosts the slot picker + booking form. Intentionally NOT through
  // Aria — Aria is a separate chatbot service and its DPDP consent
  // gate fires when the user opens the chat, not as a precondition
  // for the formal booking flow.

  const initials = doctor.name
    .replace(/^Dr\.?\s+/i, "")
    .split(" ")
    .map((n) => n[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div
      className="animate-in fade-in slide-in-from-bottom-3 duration-700"
      style={{ animationDelay: `${50 * index}ms` }}
    >
      <Card className="group relative overflow-hidden border-border hover:border-blue-500/40 hover:shadow-xl hover:shadow-blue-500/5 hover:-translate-y-0.5 transition-all duration-300">
        {/* Subtle gradient wash that intensifies on hover */}
        <div
          aria-hidden
          className="absolute inset-0 bg-gradient-to-br from-blue-500/0 to-blue-500/0 group-hover:from-blue-500/5 group-hover:to-cyan-500/5 transition-colors duration-500"
        />
        {/* Shimmer sweep on hover */}
        <div
          aria-hidden
          className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/30 to-transparent"
        />

        <CardContent className="relative p-5">
          <div className="flex gap-4">
            {/* Avatar with blue gradient ring */}
            <div className="relative shrink-0">
              <Avatar className="h-16 w-16 rounded-2xl ring-2 ring-blue-500/20 group-hover:ring-blue-500/40 transition-all">
                {doctor.image_url && <AvatarImage src={doctor.image_url} alt={doctor.name} />}
                <AvatarFallback className="rounded-2xl bg-gradient-to-br from-blue-500/15 to-blue-600/15 text-blue-700 font-bold text-lg">
                  {initials}
                </AvatarFallback>
              </Avatar>
              {/* Verified glyph */}
              <div className="absolute -bottom-1 -right-1 h-5 w-5 rounded-full bg-emerald-500 border-2 border-background flex items-center justify-center">
                <BadgeCheck className="h-3 w-3 text-white" aria-hidden />
              </div>
            </div>

            {/* Info */}
            <div className="flex-1 min-w-0">
              <div className="flex items-start justify-between gap-2 flex-wrap">
                <div className="min-w-0">
                  <h3 className={cn(
                    "font-bold text-base leading-tight tracking-tight truncate",
                    isHindi && "font-hindi",
                  )}>
                    {doctor.name}
                  </h3>
                  <p className="text-sm text-blue-700 font-semibold mt-0.5 truncate">
                    {isHindi ? doctor.specialty_hi : doctor.specialty}
                  </p>
                  {/* State medical council registration. Rendered directly
                      under the specialty so it reads like a credential line
                      ("Cardiology · Reg. #12345"). Suppressed for legacy
                      fixture rows that don't carry one. */}
                  {doctor.registration_number && (
                    <p className="text-[11px] text-muted-foreground mt-0.5 tabular-nums flex items-center gap-1">
                      <BadgeCheck className="h-3 w-3 text-emerald-600" aria-hidden />
                      <span className="font-medium text-emerald-700">
                        Reg. #{doctor.registration_number}
                      </span>
                    </p>
                  )}
                </div>
                {/* Rating chip */}
                <div className="flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 shrink-0">
                  <Star className="h-3 w-3 fill-amber-500 text-amber-500" aria-hidden />
                  <span className="font-bold text-xs text-amber-700 tabular-nums">{doctor.rating}</span>
                  <span className="text-[10px] text-amber-700/70">({doctor.review_count})</span>
                </div>
              </div>

              {/* Meta pills */}
              <div className="flex flex-wrap gap-x-3 gap-y-1 mt-2.5 text-xs text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5 text-blue-500/70" aria-hidden />
                  {doctor.experience_years} {t.common.years} {t.doctors.experience}
                </span>
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5 text-blue-500/70" aria-hidden />
                  {doctor.hospital}, {doctor.city}
                </span>
                {doctor.languages.length > 0 && (
                  <span className="inline-flex items-center gap-1">
                    <Languages className="h-3.5 w-3.5 text-blue-500/70" aria-hidden />
                    {doctor.languages.join(", ")}
                  </span>
                )}
              </div>

              {/* Available days */}
              {doctor.available_days.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-2.5">
                  {doctor.available_days.map((day) => (
                    <Badge
                      key={day}
                      variant="secondary"
                      className="text-[10px] px-1.5 py-0 h-5 font-semibold bg-blue-500/10 text-blue-700 hover:bg-blue-500/15"
                    >
                      {day}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Footer */}
          <div className="flex items-center justify-between mt-4 pt-3 border-t gap-3 flex-wrap">
            <div className="flex items-center gap-1 font-bold tabular-nums">
              <IndianRupee className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
              <span className="text-base">{doctor.consultation_fee}</span>
              <span className="text-xs text-muted-foreground font-medium ml-1">
                {t.common.perVisit}
              </span>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" asChild className="hover:border-blue-500/50">
                <Link href={`/doctors/${doctor.id}`}>{t.doctors.viewProfile}</Link>
              </Button>
              <Button
                size="sm"
                asChild
                className="shadow-md shadow-blue-500/15 group/cta"
              >
                <Link href={`/doctors/${doctor.id}#book`}>
                  {t.doctors.bookAppointment}
                  <ArrowRight className="h-3.5 w-3.5 ml-1 group-hover/cta:translate-x-0.5 transition-transform" aria-hidden />
                </Link>
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
