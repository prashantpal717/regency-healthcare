"use client";

/**
 * ProfileSwitcher — header dropdown that lets a caregiver switch
 * between their own profile and each managed dependent.
 *
 * Behaviour:
 * • Lists "My Profile" + every dependent in `active` status.
 * • Selecting a dependent stores `{id,name}` on the Zustand store under
 *   `activeDependentId` / `activeDependentName` (sessionStorage backed).
 * • The visible chip swaps from the patient's own name to
 *   "Managing — <dependent name>" with a small Users icon.
 * • Click "+ Add dependent" routes to `/portal/caregiver/dependents/add`.
 * • Click "Manage all" routes to the dependent dashboard.
 *
 * Visual + interaction match the existing UserMenu dropdown so the
 * header stays cohesive.
 */

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, usePathname } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Users, User, Plus, ArrowRightLeft } from "lucide-react";

import { useAppStore } from "@/lib/store";
import { caregiverApi, type DependentSummary } from "@/lib/api";
import { cn } from "@/lib/utils";


export function ProfileSwitcher() {
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();
  const activeDependentId   = useAppStore((s) => s.activeDependentId);
  const activeDependentName = useAppStore((s) => s.activeDependentName);
  const setActiveDependent  = useAppStore((s) => s.setActiveDependent);
  const token               = useAppStore((s) => s.token);

  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  /**
   * Switch context AND invalidate every portal-data query so the cached
   * "self" data doesn't flash for a beat when the user lands on the
   * dependent's dashboard. Includes `caregiver` queries so the chip's
   * own dependent list refreshes if it was stale.
   */
  function switchToDependent(dep: DependentSummary | null) {
    if (dep) {
      setActiveDependent({ id: dep.patient_id, name: dep.full_name });
    } else {
      setActiveDependent(null);
    }
    // refetchType: "none" — every ``["portal", ...]`` query is already
    // keyed by ``acting ?? "self"``, so switching context mounts a fresh,
    // never-fetched query that fetches correctly on its own. Refetching
    // eagerly here would run against the *still-mounted* old-keyed query
    // observer (React hasn't re-rendered with the new id yet) while
    // ``request()`` already reads the just-updated store — caching the
    // new dependent's data under the OLD key, which then gets served
    // back (wrong name) the next time that key is active again.
    qc.invalidateQueries({ queryKey: ["portal"], refetchType: "none" });
    qc.invalidateQueries({ queryKey: ["billing"] });
    qc.invalidateQueries({ queryKey: ["lab-reports"] });
    qc.invalidateQueries({ queryKey: ["prescriptions"] });
    qc.invalidateQueries({ queryKey: ["notifications"] });
    qc.invalidateQueries({ queryKey: ["appointments"] });
  }

  // Only load the dependent list when the patient is signed in — keeps the
  // network footprint zero for users who never use caregiver features.
  const { data: dependents } = useQuery({
    queryKey: ["caregiver", "dependents"],
    queryFn: caregiverApi.listDependents,
    enabled: !!token,
    staleTime: 60_000,
  });

  const active = (dependents ?? []).filter((d) => d.status === "active");

  // Click outside + Escape + route-change close handlers — same pattern
  // as the UserMenu so behaviour is consistent across header dropdowns.
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  useEffect(() => { setOpen(false); }, [pathname]);

  // Hide entirely when the user has no dependents AND isn't on a
  // caregiver page — otherwise show as a discreet "+ Manage someone"
  // entry point so it's still discoverable.
  const hasAny = active.length > 0;
  const onCaregiverPath = pathname?.startsWith("/portal/caregiver");
  if (!hasAny && !onCaregiverPath) {
    return (
      <Link
        href="/portal/caregiver/dependents/add"
        className="hidden sm:inline-flex items-center gap-1.5 rounded-full bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 ring-1 ring-cyan-500/20 px-2.5 py-1 text-[11px] font-semibold hover:bg-cyan-500/20 transition-colors"
      >
        <Users className="h-3 w-3" aria-hidden />
        Manage someone
      </Link>
    );
  }

  const activeChip = activeDependentId
    ? { label: activeDependentName ?? "Dependent", isDependent: true }
    : { label: "My Profile",                         isDependent: false };

  return (
    <div ref={wrapperRef} className="relative hidden sm:block">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className={cn(
          "flex items-center gap-1.5 px-2.5 py-1.5 rounded-full ring-1 transition-colors",
          activeChip.isDependent
            ? "bg-amber-500/10 ring-amber-500/30 text-amber-800 hover:bg-amber-500/15"
            : "bg-blue-500/5 ring-blue-500/15 hover:bg-blue-500/10",
        )}
      >
        <div className={cn(
          "h-5 w-5 rounded-full flex items-center justify-center shrink-0",
          activeChip.isDependent ? "bg-amber-500/20" : "bg-blue-500/15",
        )}>
          {activeChip.isDependent
            ? <Users className="h-3 w-3 text-amber-700" aria-hidden />
            : <User  className="h-3 w-3 text-blue-600"  aria-hidden />}
        </div>
        <span className="text-xs font-semibold truncate max-w-[120px]">
          {activeChip.label}
        </span>
        {activeChip.isDependent && (
          <span className="text-[9px] font-bold tracking-wider uppercase text-amber-700 bg-amber-500/15 rounded-full px-1.5 py-0">
            Managing
          </span>
        )}
        <ChevronDown
          className={cn("h-3 w-3 text-muted-foreground transition-transform", open && "rotate-180")}
          aria-hidden
        />
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 top-full mt-2 w-64 z-50 rounded-lg border bg-background shadow-lg animate-in fade-in slide-in-from-top-1 duration-150"
        >
          {/* Self option */}
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              switchToDependent(null);
              setOpen(false);
              router.push("/portal");
            }}
            className={cn(
              "w-full flex items-center gap-2.5 px-3 py-2.5 text-sm hover:bg-accent text-left transition-colors",
              !activeChip.isDependent && "bg-blue-500/5",
            )}
          >
            <div className="h-8 w-8 rounded-full bg-blue-500/15 flex items-center justify-center shrink-0">
              <User className="h-4 w-4 text-blue-600" aria-hidden />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold">My Profile</p>
              <p className="text-[10px] text-muted-foreground">Switch back to your own records</p>
            </div>
          </button>

          {hasAny && (
            <>
              <div className="border-t" />
              <p className="text-[9px] font-bold tracking-wider uppercase text-muted-foreground px-3 pt-2">
                Managing
              </p>
              <div className="max-h-64 overflow-y-auto p-1">
                {active.map((d) => (
                  <DependentRow
                    key={d.patient_id}
                    dependent={d}
                    isActive={activeDependentId === d.patient_id}
                    onSelect={() => {
                      switchToDependent(d);
                      setOpen(false);
                      // Land on the patient-portal dashboard — the
                      // sidebar nav now operates against the dependent
                      // because the X-Acting-For header is auto-attached
                      // by ``request()`` in lib/api.ts.
                      router.push("/portal");
                    }}
                  />
                ))}
              </div>
            </>
          )}

          <div className="border-t p-1">
            <Link
              role="menuitem"
              href="/portal/caregiver/dependents/add"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent transition-colors text-cyan-700"
            >
              <Plus className="h-4 w-4" aria-hidden />
              Add a dependent
            </Link>
            <Link
              role="menuitem"
              href="/portal/caregiver/dependents"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent transition-colors text-muted-foreground"
            >
              <ArrowRightLeft className="h-4 w-4" aria-hidden />
              Manage all dependents
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}


function DependentRow({ dependent, isActive, onSelect }: {
  dependent: DependentSummary; isActive: boolean; onSelect: () => void;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      onClick={onSelect}
      className={cn(
        "w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent text-left transition-colors",
        isActive && "bg-amber-500/10",
      )}
    >
      <div className="h-8 w-8 rounded-full bg-amber-500/15 text-amber-700 flex items-center justify-center text-[11px] font-bold shrink-0">
        {dependent.photo_initials ?? dependent.full_name.charAt(0).toUpperCase()}
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold truncate">{dependent.full_name}</p>
        <p className="text-[10px] text-muted-foreground truncate">
          {dependent.age != null && `Age ${dependent.age} · `}
          {dependent.is_minor ? "Minor" : prettyRelationship(dependent.relationship_type)}
        </p>
      </div>
    </button>
  );
}


function prettyRelationship(t: DependentSummary["relationship_type"]): string {
  return ({
    parent_of_minor:      "Parent",
    guardian_of_minor:    "Guardian",
    adult_child_of_elder: "Elder parent",
    legal_guardian:       "Legal ward",
    spouse_caregiver:     "Spouse",
  } as const)[t];
}
