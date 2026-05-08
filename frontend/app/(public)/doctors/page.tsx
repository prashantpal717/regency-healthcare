"use client";

import { useState, useEffect, useDeferredValue } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Search, SlidersHorizontal, X } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { doctorsApi, specialtiesApi } from "@/lib/api";
import { DoctorCard } from "@/components/doctors/DoctorCard";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const CITIES = ["Kanpur", "Lucknow", "Gorakhpur"];

export default function DoctorsPage() {
  const { t, isHindi } = useI18n();
  const searchParams = useSearchParams();
  const router = useRouter();

  const [search, setSearch] = useState(searchParams.get("search") ?? "");
  const [specialty, setSpecialty] = useState(searchParams.get("specialty") ?? "");
  const [city, setCity] = useState(searchParams.get("city") ?? "");
  const deferredSearch = useDeferredValue(search);

  // Sync filters into URL for shareability
  useEffect(() => {
    const params = new URLSearchParams();
    if (deferredSearch) params.set("search", deferredSearch);
    if (specialty) params.set("specialty", specialty);
    if (city) params.set("city", city);
    router.replace(`/doctors${params.toString() ? `?${params}` : ""}`, { scroll: false });
  }, [deferredSearch, specialty, city, router]);

  const { data: doctors = [], isLoading } = useQuery({
    queryKey: ["doctors", deferredSearch, specialty, city],
    queryFn: () =>
      doctorsApi.list({
        search: deferredSearch || undefined,
        specialty: specialty || undefined,
        city: city || undefined,
      }),
    staleTime: 30_000,
  });

  const { data: specialties = [] } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  const hasFilters = !!(search || specialty || city);
  const clearFilters = () => { setSearch(""); setSpecialty(""); setCity(""); };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      {/* Header */}
      <div className="mb-8">
        <h1 className={cn("text-3xl font-bold mb-2", isHindi && "font-hindi")}>
          {t.doctors.title}
        </h1>
        <p className={cn("text-muted-foreground", isHindi && "font-hindi")}>
          {t.doctors.subtitle}
        </p>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3 mb-6">
        {/* Search */}
        <div className="relative flex-1">
          <Search
            className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none"
            aria-hidden
          />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t.doctors.searchPlaceholder}
            className="pl-9"
            aria-label={t.common.search}
          />
          {search && (
            <button
              onClick={() => setSearch("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label={t.common.clear}
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
          )}
        </div>

        {/* Specialty filter */}
        <Select value={specialty || "__all__"} onValueChange={(v) => setSpecialty(v === "__all__" ? "" : v)}>
          <SelectTrigger className="w-full sm:w-52" aria-label={t.doctors.filterBySpecialty}>
            <SlidersHorizontal className="h-4 w-4 mr-2 text-muted-foreground" aria-hidden />
            <SelectValue placeholder={t.doctors.filterBySpecialty} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t.doctors.filterBySpecialty}</SelectItem>
            {specialties.map((s) => (
              <SelectItem key={s.id} value={s.name}>
                {isHindi ? s.name_hi : s.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {/* City filter */}
        <Select value={city || "__all__"} onValueChange={(v) => setCity(v === "__all__" ? "" : v)}>
          <SelectTrigger className="w-full sm:w-44" aria-label={t.doctors.filterByCity}>
            <SelectValue placeholder={t.doctors.filterByCity} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t.doctors.filterByCity}</SelectItem>
            {CITIES.map((c) => (
              <SelectItem key={c} value={c}>{c}</SelectItem>
            ))}
          </SelectContent>
        </Select>

        {hasFilters && (
          <Button variant="ghost" onClick={clearFilters} className="shrink-0 gap-1.5">
            <X className="h-4 w-4" aria-hidden />
            {t.common.clear}
          </Button>
        )}
      </div>

      {/* Results count */}
      {!isLoading && (
        <p className="text-sm text-muted-foreground mb-4">
          {doctors.length} doctor{doctors.length !== 1 ? "s" : ""} found
          {hasFilters ? " for your search" : ""}
        </p>
      )}

      {/* Grid */}
      {isLoading ? (
        <div className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-52 rounded-xl" />
          ))}
        </div>
      ) : doctors.length === 0 ? (
        <div className="text-center py-16">
          <p className="text-muted-foreground">{t.common.notFound}</p>
          {hasFilters && (
            <Button variant="link" onClick={clearFilters} className="mt-2">
              {t.common.clear} filters
            </Button>
          )}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {doctors.map((doc) => (
            <DoctorCard key={doc.id} doctor={doc} />
          ))}
        </div>
      )}
    </div>
  );
}
