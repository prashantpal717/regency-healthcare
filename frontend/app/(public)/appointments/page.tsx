"use client";

import Link from "next/link";
import { Calendar, Search, User } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export default function AppointmentsPage() {
  const { t, isHindi } = useI18n();
  const token = useAppStore((s) => s.token);

  return (
    <div className="max-w-3xl mx-auto px-4 sm:px-6 py-16 text-center">
      <div className="h-16 w-16 rounded-full bg-primary/10 flex items-center justify-center mx-auto mb-6">
        <Calendar className="h-8 w-8 text-primary" aria-hidden />
      </div>

      <h1 className={cn("text-3xl font-bold mb-3", isHindi && "font-hindi")}>
        {t.appointments.title}
      </h1>

      <p className={cn("text-muted-foreground mb-8", isHindi && "font-hindi")}>
        {token
          ? "View and manage all your upcoming and past appointments."
          : "Book an appointment with our specialist doctors or login to view your existing appointments."}
      </p>

      <div className="grid sm:grid-cols-2 gap-4 text-left mb-8">
        <Card className="hover:border-primary/40 transition-colors">
          <CardContent className="p-6">
            <Search className="h-8 w-8 text-primary mb-3" aria-hidden />
            <h3 className="font-semibold mb-1">Find a Doctor</h3>
            <p className="text-sm text-muted-foreground mb-4">
              Search across 50+ specialists in Kanpur, Lucknow &amp; Gorakhpur and book a slot.
            </p>
            <Button asChild className="w-full">
              <Link href="/doctors">{t.doctors.title}</Link>
            </Button>
          </CardContent>
        </Card>

        <Card className="hover:border-primary/40 transition-colors">
          <CardContent className="p-6">
            <User className="h-8 w-8 text-primary mb-3" aria-hidden />
            <h3 className="font-semibold mb-1">
              {token ? "My Appointments" : "Patient Portal"}
            </h3>
            <p className="text-sm text-muted-foreground mb-4">
              {token
                ? "View, reschedule or cancel your appointments."
                : "Login to view your appointment history and health records."}
            </p>
            <Button variant="outline" asChild className="w-full">
              <Link href={token ? "/portal/appointments" : "/portal/login"}>
                {token ? t.appointments.title : t.nav.login}
              </Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
