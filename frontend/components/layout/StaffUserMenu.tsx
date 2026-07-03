"use client";

/**
 * StaffUserMenu — the shared "name chip → dropdown" for staff portals.
 *
 * The single source of truth for the consolidated profile menu; the unified
 * `StaffShell` topbar renders it on every staff surface with the portal's
 * registry accent. It mirrors the patient portal's `PatientUserMenu`
 * exactly so every portal feels like one product:
 *
 *   chip (avatar + name + role + chevron)
 *     └─ dropdown: identity header · Portal home · My Profile · Logout
 *
 * Per `docs/portal-design-system.md` §5, Profile + Portal-home + Logout all
 * live INSIDE this one dropdown — portals must NOT render a standalone
 * "Sign Out" button in the header or sidebar.
 *
 * Only the `accent` differs between portals; structure + behaviour are fixed.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { ChevronDown, LogOut, User, type LucideIcon } from "lucide-react";

import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { useSignOut } from "@/lib/hooks/useSignOut";
import { cn } from "@/lib/utils";

/** Human-readable role descriptors (English — internal staff labels). */
const STAFF_ROLE_LABELS: Record<string, string> = {
  admin: "Administrator",
  doctor: "Clinician",
  pharmacist: "Pharmacy Staff",
  senior_pharmacist: "Senior Pharmacist",
  inventory_manager: "Inventory Manager",
  nurse: "Nursing Staff",
  front_desk: "Reception",
  finance: "Finance",
  billing_exec: "Billing Executive",
  cashier: "Cashier",
  lab_technician: "Lab Technician",
  pathologist: "Pathologist",
  employee: "Employee",
  hr_manager: "HR Manager",
  payroll_admin: "Payroll Admin",
};

/** Accent → literal Tailwind classes (kept literal so they survive purging).
 *  Covers every `StaffAccent` in `lib/staff/registry.ts` — the unified
 *  StaffShell passes the portal's registry accent straight through. */
type Accent =
  | "emerald" | "violet" | "teal" | "cyan" | "blue" | "rose"
  | "amber" | "orange" | "indigo" | "pink" | "sky" | "fuchsia";
const ACCENT: Record<Accent, { chip: string; ring: string; avatar: string; icon: string }> = {
  emerald: { chip: "bg-emerald-500/5 border-emerald-500/15 hover:bg-emerald-500/10", ring: "focus-visible:ring-emerald-500/40", avatar: "bg-emerald-500/15", icon: "text-emerald-600" },
  violet:  { chip: "bg-violet-500/5 border-violet-500/15 hover:bg-violet-500/10",   ring: "focus-visible:ring-violet-500/40",  avatar: "bg-violet-500/15",  icon: "text-violet-600" },
  teal:    { chip: "bg-teal-500/5 border-teal-500/15 hover:bg-teal-500/10",         ring: "focus-visible:ring-teal-500/40",    avatar: "bg-teal-500/15",    icon: "text-teal-600" },
  cyan:    { chip: "bg-cyan-500/5 border-cyan-500/15 hover:bg-cyan-500/10",         ring: "focus-visible:ring-cyan-500/40",    avatar: "bg-cyan-500/15",    icon: "text-cyan-600" },
  blue:    { chip: "bg-blue-500/5 border-blue-500/15 hover:bg-blue-500/10",         ring: "focus-visible:ring-blue-500/40",    avatar: "bg-blue-500/15",    icon: "text-blue-600" },
  // Blood Bank portal accent — the universal blood-red cue.
  rose:    { chip: "bg-rose-500/5 border-rose-500/15 hover:bg-rose-500/10",         ring: "focus-visible:ring-rose-500/40",    avatar: "bg-rose-500/15",    icon: "text-rose-600" },
  amber:   { chip: "bg-amber-500/5 border-amber-500/15 hover:bg-amber-500/10",      ring: "focus-visible:ring-amber-500/40",   avatar: "bg-amber-500/15",   icon: "text-amber-600" },
  orange:  { chip: "bg-orange-500/5 border-orange-500/15 hover:bg-orange-500/10",   ring: "focus-visible:ring-orange-500/40",  avatar: "bg-orange-500/15",  icon: "text-orange-600" },
  indigo:  { chip: "bg-indigo-500/5 border-indigo-500/15 hover:bg-indigo-500/10",   ring: "focus-visible:ring-indigo-500/40",  avatar: "bg-indigo-500/15",  icon: "text-indigo-600" },
  pink:    { chip: "bg-pink-500/5 border-pink-500/15 hover:bg-pink-500/10",         ring: "focus-visible:ring-pink-500/40",    avatar: "bg-pink-500/15",    icon: "text-pink-600" },
  sky:     { chip: "bg-sky-500/5 border-sky-500/15 hover:bg-sky-500/10",            ring: "focus-visible:ring-sky-500/40",     avatar: "bg-sky-500/15",     icon: "text-sky-600" },
  // IPD portal accent.
  fuchsia: { chip: "bg-fuchsia-500/5 border-fuchsia-500/15 hover:bg-fuchsia-500/10", ring: "focus-visible:ring-fuchsia-500/40", avatar: "bg-fuchsia-500/15", icon: "text-fuchsia-600" },
};

interface StaffUserMenuProps {
  /** Portal accent — the only thing that varies between portals. */
  accent: Accent;
  /** Avatar icon (e.g. Stethoscope, ConciergeBell, FlaskConical). */
  icon?: LucideIcon;
  /** Portal landing route + label for the first dropdown link. */
  portalHomeHref: string;
  portalHomeLabel: string;
  /** Where Logout sends the user (their portal's login screen). */
  loginRedirect: string;
}

export function StaffUserMenu({
  accent,
  icon: AvatarIcon = User,
  portalHomeHref,
  portalHomeLabel,
  loginRedirect,
}: StaffUserMenuProps) {
  const { t } = useI18n();
  const pathname = usePathname();
  const signOut = useSignOut(loginRedirect);

  const displayName = useAppStore((s) => s.displayName);
  const username = useAppStore((s) => s.username);
  const role = useAppStore((s) => s.role);
  const token = useAppStore((s) => s.token);

  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // Close on outside-click.
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);

  // Close on Escape.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  // Close on route change.
  useEffect(() => { setOpen(false); }, [pathname]);

  // Staff chrome only — hide for signed-out / patient sessions.
  if (!token || !role || role === "patient") return null;

  const a = ACCENT[accent];
  const label = displayName || username || "Staff";
  const roleLabel = STAFF_ROLE_LABELS[role] ?? role;

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className={cn(
          "flex items-center gap-2 px-2.5 sm:px-3 py-1.5 rounded-full border transition-colors",
          a.chip,
          "focus-visible:outline-none focus-visible:ring-2",
          a.ring,
        )}
      >
        <div className={cn("h-6 w-6 rounded-full flex items-center justify-center shrink-0", a.avatar)}>
          <AvatarIcon className={cn("h-3.5 w-3.5", a.icon)} aria-hidden />
        </div>
        <div className="hidden sm:flex flex-col leading-tight text-left">
          <span className="text-xs font-semibold text-foreground truncate max-w-[140px]">{label}</span>
          <span className="text-[10px] text-muted-foreground truncate max-w-[140px]">{roleLabel}</span>
        </div>
        <ChevronDown
          className={cn("h-3.5 w-3.5 text-muted-foreground transition-transform shrink-0", open && "rotate-180")}
          aria-hidden
        />
      </button>

      {open && (
        <div
          role="menu"
          className={cn(
            "absolute right-0 top-full mt-2 w-64 z-50",
            "rounded-lg border bg-background shadow-lg",
            "animate-in fade-in slide-in-from-top-1 duration-150",
          )}
        >
          {/* Identity header */}
          <div className="px-3 py-2.5 border-b">
            <p className="text-sm font-semibold truncate">{label}</p>
            {username && <p className="text-[11px] text-muted-foreground truncate">@{username}</p>}
            <p className="text-[10px] text-muted-foreground mt-0.5">{roleLabel}</p>
          </div>

          <div className="p-1">
            <Link
              href={portalHomeHref}
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <AvatarIcon className={cn("h-4 w-4", a.icon)} aria-hidden />
              <span className="flex-1">{portalHomeLabel}</span>
            </Link>

            <Link
              href="/staff/profile"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <User className={cn("h-4 w-4", a.icon)} aria-hidden />
              <span className="flex-1">{t.staffPortal.editProfile}</span>
            </Link>

            <button
              type="button"
              role="menuitem"
              onClick={() => { setOpen(false); void signOut(); }}
              className={cn(
                "w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm transition-colors",
                "text-muted-foreground hover:bg-destructive/10 hover:text-destructive",
              )}
            >
              <LogOut className="h-4 w-4" aria-hidden />
              <span className="flex-1 text-left">{t.staffLogin.signOut}</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
