"use client";

/**
 * Doctors directory.
 *
 * Layout:
 *   1. Hero band — animated mesh, eyebrow + title + subtitle, and a
 *      compact result counter that flips in/out as filters change.
 *   2. Quick-pick specialty chips — first six specialties as one-tap
 *      filters for fast browsing, with an "all" option to clear them.
 *   3. Filter row — search + specialty select + city select. Search
 *      auto-debounces via `useDeferredValue`.
 *   4. Results grid — `DoctorCard`s with cascading stagger entrance.
 *
 * All filter state is mirrored into the URL via `router.replace()` so the
 * page is deep-linkable (e.g. `/doctors?specialty=Cardiology&city=Kanpur`).
 */

import { useState, useEffect, useDeferredValue } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import {
  Search, SlidersHorizontal, X, Sparkles, MapPin, Stethoscope,
  ChevronLeft, ChevronRight,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorsApi, specialtiesApi, type Specialty } from "@/lib/api";
import { DoctorCard } from "@/components/doctors/DoctorCard";
import { SpecialtyIcon, getSpecialtyTheme } from "@/components/specialty/SpecialtyIcon";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const CITIES = ["Kanpur", "Lucknow", "Gorakhpur"];
// Page size for the public doctor directory. 10 keeps the grid scannable
// on a single screen and matches the user-facing pagination expectations
// ("first 10 doctors A→Z, then page 2 for the next 10").
const PAGE_SIZE = 10;

export default function DoctorsPage() {
  const { t, isHindi } = useI18n();
  const searchParams = useSearchParams();
  const router = useRouter();

  const [search, setSearch] = useState(searchParams.get("search") ?? "");
  const [specialty, setSpecialty] = useState(searchParams.get("specialty") ?? "");
  const [city, setCity] = useState(searchParams.get("city") ?? "");
  // Page is 1-indexed to match the backend query param.
  const [page, setPage] = useState(() => {
    const raw = parseInt(searchParams.get("page") ?? "1", 10);
    return Number.isFinite(raw) && raw > 0 ? raw : 1;
  });
  const deferredSearch = useDeferredValue(search);

  // Reset to page 1 whenever any filter that changes the result set is
  // edited — otherwise the user could be left stranded on page 12 of a
  // 3-page result. The page state itself is excluded from the trigger
  // intentionally; only filter changes reset.
  useEffect(() => {
    setPage(1);
  }, [deferredSearch, specialty, city]);

  useEffect(() => {
    const params = new URLSearchParams();
    if (deferredSearch) params.set("search", deferredSearch);
    if (specialty) params.set("specialty", specialty);
    if (city) params.set("city", city);
    if (page > 1) params.set("page", String(page));
    router.replace(`/doctors${params.toString() ? `?${params}` : ""}`, { scroll: false });
  }, [deferredSearch, specialty, city, page, router]);

  // ``keepPreviousData`` keeps the previous page on screen while the next
  // page is loading — avoids a jarring skeleton flash when paginating.
  const { data: doctorsPage, isLoading } = useQuery({
    queryKey: ["doctors", deferredSearch, specialty, city, page],
    queryFn: () =>
      doctorsApi.listPage({
        page,
        size: PAGE_SIZE,
        sort: "name",
        search: deferredSearch || undefined,
        specialty: specialty || undefined,
        city: city || undefined,
      }),
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  });
  const doctors = doctorsPage?.items ?? [];
  const total = doctorsPage?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const { data: specialties = [] } = useQuery({
    queryKey: ["specialties"],
    queryFn: specialtiesApi.list,
    staleTime: 5 * 60_000,
  });

  const hasFilters = !!(search || specialty || city);
  const clearFilters = () => { setSearch(""); setSpecialty(""); setCity(""); };

  // The six most "browseable" specialties shown as quick-pick chips.
  // Falls back to the API's order if there are fewer.
  const quickPicks = specialties.slice(0, 6);

  return (
    <div className="relative">
      {/* ─── Hero band ──────────────────────────────────────────────── */}
      <section className="relative overflow-hidden">
        <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-background via-blue-50/30 to-background dark:via-blue-950/20" />
        <div aria-hidden className="absolute -top-24 left-1/4 h-[28rem] w-[28rem] rounded-full bg-blue-500/15 blur-3xl motion-safe:animate-blob" />
        <div aria-hidden className="absolute -top-16 right-0 h-[26rem] w-[26rem] rounded-full bg-cyan-400/15 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-9s" }} />
        <div
          aria-hidden
          className="absolute inset-0 -z-10 opacity-[0.04] [background-image:linear-gradient(to_right,#000_1px,transparent_1px),linear-gradient(to_bottom,#000_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_top,#000_30%,transparent_70%)]"
        />

        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 sm:pt-20 pb-8 relative">
          <div className="max-w-3xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/20 bg-blue-500/5 backdrop-blur-sm px-3 py-1 text-[11px] font-semibold tracking-[0.18em] uppercase text-blue-700 dark:text-blue-300 animate-in fade-in slide-in-from-bottom-2 duration-700">
              <Sparkles className="h-3.5 w-3.5" aria-hidden />
              {t.doctors.eyebrow}
            </div>

            <h1
              className={cn(
                "mt-5 text-balance font-bold tracking-tight leading-[1.1] text-foreground animate-in fade-in slide-in-from-bottom-3 duration-700",
                "text-3xl sm:text-5xl",
                isHindi && "font-hindi"
              )}
              style={{ animationDelay: "80ms" }}
            >
              {t.doctors.title}
            </h1>
            <p
              className={cn(
                "mt-3 max-w-2xl text-pretty text-base sm:text-lg text-muted-foreground leading-relaxed animate-in fade-in slide-in-from-bottom-4 duration-700",
                isHindi && "font-hindi"
              )}
              style={{ animationDelay: "160ms" }}
            >
              {t.doctors.subtitle}
            </p>
          </div>
        </div>
      </section>

      {/* ─── Quick-pick specialty chips ─────────────────────────────── */}
      {quickPicks.length > 0 && (
        <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-3">
          <div className="flex items-center gap-2 mb-3 text-xs text-muted-foreground">
            <Stethoscope className="h-3.5 w-3.5" aria-hidden />
            <span className="font-medium uppercase tracking-wide">{t.doctors.quickPick}</span>
          </div>
          <div className="flex flex-wrap gap-2 animate-in fade-in slide-in-from-bottom-3 duration-700">
            {/* "All specialties" chip — visible when a quick-pick is active */}
            <button
              type="button"
              onClick={() => setSpecialty("")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm font-medium transition-all",
                "hover:border-blue-500/40 hover:bg-blue-500/5",
                specialty === ""
                  ? "border-blue-600 bg-blue-600 text-white shadow-md shadow-blue-500/30"
                  : "border-border bg-background"
              )}
              aria-pressed={specialty === ""}
            >
              {t.doctors.allSpecialties}
            </button>
            {quickPicks.map((s: Specialty) => {
              const active = specialty === s.name;
              const theme = getSpecialtyTheme(s.name);
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSpecialty(active ? "" : s.name)}
                  className={cn(
                    "group/chip inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm font-medium transition-all duration-300",
                    "hover:-translate-y-0.5",
                    active
                      ? "border-blue-600 bg-blue-600 text-white shadow-md shadow-blue-500/30"
                      : "border-border bg-background hover:border-blue-500/40 hover:bg-blue-500/5",
                  )}
                  aria-pressed={active}
                >
                  {/* Icon — when the chip is active the icon is forced to
                      white so it contrasts with the blue background; when
                      inactive it carries the specialty's theme colour. */}
                  <SpecialtyIcon
                    name={s.name}
                    size="sm"
                    className={cn(
                      "transition-transform duration-300 group-hover/chip:scale-110",
                      active ? "!text-white" : theme.fg,
                    )}
                  />
                  {isHindi ? s.name_hi : s.name}
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* ─── Filter row ─────────────────────────────────────────────── */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-4 pb-6">
        <div className="rounded-2xl border bg-card/80 backdrop-blur-sm p-3 sm:p-4 shadow-sm">
          <div className="flex flex-col sm:flex-row gap-3">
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
                className="pl-9 h-11 bg-background"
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
              <SelectTrigger className="w-full sm:w-52 h-11" aria-label={t.doctors.filterBySpecialty}>
                <SlidersHorizontal className="h-4 w-4 mr-2 text-muted-foreground" aria-hidden />
                <SelectValue placeholder={t.doctors.filterBySpecialty} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">{t.doctors.allSpecialties}</SelectItem>
                {specialties.map((s) => (
                  <SelectItem key={s.id} value={s.name}>
                    {isHindi ? s.name_hi : s.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            {/* City filter */}
            <Select value={city || "__all__"} onValueChange={(v) => setCity(v === "__all__" ? "" : v)}>
              <SelectTrigger className="w-full sm:w-44 h-11" aria-label={t.doctors.filterByCity}>
                <MapPin className="h-4 w-4 mr-2 text-muted-foreground" aria-hidden />
                <SelectValue placeholder={t.doctors.filterByCity} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">{t.doctors.allCities}</SelectItem>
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
        </div>

        {/* Results counter — shows total across all pages plus the
            current slice, so users know how big the result set is even
            while looking at page 1 of N. */}
        {!isLoading && (
          <p className="text-sm text-muted-foreground mt-4 px-1 animate-in fade-in duration-500" key={total}>
            <span className="font-bold text-foreground tabular-nums">{total}</span>{" "}
            {t.doctors.resultsFound}
            {totalPages > 1 && (
              <span className="text-muted-foreground/70">
                {" "}· page <span className="font-semibold text-foreground tabular-nums">{page}</span>
                {" "}of <span className="font-semibold text-foreground tabular-nums">{totalPages}</span>
              </span>
            )}
            {hasFilters && <span className="text-muted-foreground/70"> · filters active</span>}
          </p>
        )}
      </section>

      {/* ─── Results grid ───────────────────────────────────────────── */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-20">
        {isLoading ? (
          <div className="grid gap-4 md:grid-cols-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-60 rounded-xl" />
            ))}
          </div>
        ) : doctors.length === 0 ? (
          <div className="text-center py-20 rounded-2xl border border-dashed bg-muted/30">
            <div className="h-14 w-14 rounded-full bg-blue-500/10 flex items-center justify-center mx-auto mb-4">
              <Search className="h-6 w-6 text-blue-600" aria-hidden />
            </div>
            <p className="font-semibold text-foreground">No doctors match your filters</p>
            <p className="text-sm text-muted-foreground mt-1">Try clearing them and browsing all specialists.</p>
            {hasFilters && (
              <Button variant="outline" onClick={clearFilters} className="mt-4">
                <X className="h-4 w-4 mr-1.5" aria-hidden />
                {t.common.clear} filters
              </Button>
            )}
          </div>
        ) : (
          <>
            <div className="grid gap-4 md:grid-cols-2">
              {doctors.map((doc, i) => (
                <DoctorCard key={doc.id} doctor={doc} index={i} />
              ))}
            </div>

            {/* Horizontal page navigator. Built from a windowed numeric
                strip (current ±2) so it stays compact even with 19+ pages,
                with ellipsis sentinels indicating skipped ranges. */}
            {totalPages > 1 && (
              <Pagination
                page={page}
                totalPages={totalPages}
                onChange={(p) => {
                  setPage(p);
                  // Snap back to the top of the results so the user sees
                  // page 2's "Dr. Anita…" without manual scrolling.
                  if (typeof window !== "undefined") {
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  }
                }}
              />
            )}
          </>
        )}
      </section>
    </div>
  );
}

// ─── Pagination ──────────────────────────────────────────────────────────────
/**
 * Compact horizontal page navigator.
 *
 * Layout (current = 5, total = 19):
 *   ‹  1  …  3  4  [5]  6  7  …  19  ›
 *
 * The numeric strip always shows the current page, two neighbours either
 * side, and the first + last pages. Gaps are filled with an unclickable
 * ellipsis so the bar stays the same width regardless of total length.
 */
function Pagination({
  page,
  totalPages,
  onChange,
}: {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
}) {
  // Build the windowed list of page tokens. ``"…"`` represents an
  // ellipsis (rendered as a non-interactive spacer).
  const tokens: (number | "…")[] = [];
  const window = 2;
  const push = (v: number | "…") => {
    if (v === "…" && tokens[tokens.length - 1] === "…") return;
    tokens.push(v);
  };
  for (let p = 1; p <= totalPages; p++) {
    if (
      p === 1 ||
      p === totalPages ||
      (p >= page - window && p <= page + window)
    ) {
      push(p);
    } else {
      push("…");
    }
  }

  return (
    <nav
      aria-label="Doctor directory pagination"
      className="mt-8 flex items-center justify-center gap-1 flex-wrap"
    >
      <Button
        variant="outline"
        size="sm"
        onClick={() => onChange(Math.max(1, page - 1))}
        disabled={page === 1}
        aria-label="Previous page"
        className="gap-1"
      >
        <ChevronLeft className="h-4 w-4" aria-hidden />
        <span className="hidden sm:inline">Prev</span>
      </Button>

      <ol className="flex items-center gap-1">
        {tokens.map((tok, i) =>
          tok === "…" ? (
            <li
              key={`gap-${i}`}
              className="px-2 text-muted-foreground select-none"
              aria-hidden
            >
              …
            </li>
          ) : (
            <li key={tok}>
              <button
                type="button"
                onClick={() => onChange(tok)}
                aria-current={tok === page ? "page" : undefined}
                aria-label={`Go to page ${tok}`}
                className={cn(
                  "min-w-9 h-9 px-3 rounded-md text-sm font-medium tabular-nums transition-colors",
                  tok === page
                    ? "bg-blue-600 text-white shadow-md shadow-blue-500/30"
                    : "hover:bg-blue-500/10 hover:text-blue-700 border border-border"
                )}
              >
                {tok}
              </button>
            </li>
          )
        )}
      </ol>

      <Button
        variant="outline"
        size="sm"
        onClick={() => onChange(Math.min(totalPages, page + 1))}
        disabled={page === totalPages}
        aria-label="Next page"
        className="gap-1"
      >
        <span className="hidden sm:inline">Next</span>
        <ChevronRight className="h-4 w-4" aria-hidden />
      </Button>
    </nav>
  );
}
