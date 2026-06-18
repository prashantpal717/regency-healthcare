"use client";

import Link from "next/link";
import { ArrowRight, BarChart3, Pill, MessageSquareWarning, Lock, ClipboardList, HeartPulse, MonitorCheck, IndianRupee, Microscope, Users, Briefcase, Droplet, Boxes } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import type { StaffRole } from "@/lib/store";
import { Card, CardContent } from "@/components/ui/card";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

interface PortalCardConfig {
  href: string;
  key: "doctor" | "operations" | "pharmacy" | "grievance" | "nurse" | "frontdesk" | "billing" | "lab" | "bloodBank" | "employee" | "hr" | "inventory";
  icon: typeof BarChart3;
  allow: StaffRole[];
  accent: string;
}

const PORTALS: PortalCardConfig[] = [
  {
    href: "/doctor/dashboard",
    key: "doctor",
    icon: ClipboardList,
    allow: ["doctor"],
    accent: "from-emerald-500/20 to-teal-500/10 ring-emerald-500/30",
  },
  {
    href: "/operations",
    key: "operations",
    icon: BarChart3,
    allow: ["admin"],
    accent: "from-blue-500/15 to-primary/10 ring-blue-500/20",
  },
  {
    href: "/pharmacy",
    key: "pharmacy",
    icon: Pill,
    allow: ["pharmacist"],
    accent: "from-amber-500/15 to-amber-500/5 ring-amber-500/20",
  },
  {
    href: "/nurse",
    key: "nurse",
    icon: HeartPulse,
    allow: ["nurse"],
    accent: "from-pink-500/15 to-pink-500/5 ring-pink-500/20",
  },
  {
    href: "/admin/grievances",
    key: "grievance",
    icon: MessageSquareWarning,
    allow: ["admin"],
    accent: "from-rose-500/15 to-rose-500/5 ring-rose-500/20",
  },
  {
    href: "/frontdesk",
    key: "frontdesk",
    icon: MonitorCheck,
    allow: ["front_desk", "admin"],
    accent: "from-violet-500/15 to-violet-500/5 ring-violet-500/20",
  },
  {
    // Finance lands on the catalogue config; cashier/billing_exec land on the
    // desk dashboard. /billing/dashboard is reachable by all billing roles.
    href: "/billing/dashboard",
    key: "billing",
    icon: IndianRupee,
    allow: ["finance", "billing_exec", "cashier", "admin"],
    accent: "from-emerald-500/15 to-emerald-500/5 ring-emerald-500/20",
  },
  {
    href: "/lab",
    key: "lab",
    icon: Microscope,
    allow: ["admin", "lab_technician", "pathologist"],
    accent: "from-cyan-500/15 to-cyan-500/5 ring-cyan-500/20",
  },
  {
    href: "/blood-bank",
    key: "bloodBank",
    icon: Droplet,
    allow: ["admin", "blood_bank_technician", "blood_bank_officer"],
    accent: "from-red-500/15 to-rose-500/5 ring-red-500/20",
  },
  {
    href: "/employee",
    key: "employee",
    icon: Users,
    allow: ["employee", "hr_manager", "payroll_admin", "admin"],
    accent: "from-blue-500/15 to-indigo-500/5 ring-blue-500/20",
  },
  {
    href: "/hr",
    key: "hr",
    icon: Briefcase,
    allow: ["hr_manager", "admin"],
    accent: "from-indigo-500/15 to-blue-500/5 ring-indigo-500/20",
  },
  {
    href: "/inventory",
    key: "inventory",
    icon: Boxes,
    allow: ["inventory_manager", "store_keeper", "procurement_officer", "admin"],
    accent: "from-amber-500/15 to-orange-500/5 ring-amber-500/20",
  },
];

function StaffPortalInner() {
  const { t, isHindi } = useI18n();
  const role = useAppStore((s) => s.role);
  const displayName = useAppStore((s) => s.displayName);

  return (
    <div>
      {/* Welcome */}
      <div className="mb-8 sm:mb-10">
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
          {t.staffPortal.eyebrow}
        </p>
        <h1 className={cn(
          "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
          isHindi && "font-hindi"
        )}>
          {t.staffPortal.title}
          {displayName ? `, ${displayName.split(" ")[0]}` : ""}.
        </h1>
        <p className={cn(
          "text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl",
          isHindi && "font-hindi"
        )}>
          {t.staffPortal.subtitle}
        </p>
      </div>

      {/* Portal tiles */}
      <div className="grid gap-4 sm:gap-5 grid-cols-1 sm:grid-cols-2 lg:grid-cols-2 xl:grid-cols-4">
        {PORTALS.map(({ href, key, icon: Icon, allow, accent }) => {
          const card = t.staffPortal.cards[key];
          const allowed = role !== null && role !== "patient" && allow.includes(role as StaffRole);

          const inner = (
            <Card
              className={cn(
                "h-full overflow-hidden transition-all duration-300 ring-1",
                allowed
                  ? "hover:shadow-lg hover:-translate-y-0.5 cursor-pointer"
                  : "opacity-60 cursor-not-allowed",
                "ring-border"
              )}
            >
              <div className={cn(
                "h-2 w-full bg-gradient-to-r",
                accent.split(" ")[0],
                accent.split(" ")[1]
              )} />
              <CardContent className="p-5 flex flex-col gap-4 h-full">
                <div className="flex items-center justify-between">
                  <div className={cn(
                    "h-11 w-11 rounded-xl flex items-center justify-center bg-gradient-to-br ring-1",
                    accent
                  )}>
                    <Icon className="h-5 w-5 text-primary" aria-hidden />
                  </div>
                  {!allowed && (
                    <span className="text-[10px] font-medium text-muted-foreground inline-flex items-center gap-1 bg-muted px-2 py-1 rounded-full">
                      <Lock className="h-3 w-3" aria-hidden />
                      {t.staffPortal.locked}
                    </span>
                  )}
                </div>
                <div className="flex-1">
                  <h3 className={cn("font-semibold text-base mb-1", isHindi && "font-hindi")}>
                    {card.title}
                  </h3>
                  <p className={cn("text-xs text-muted-foreground leading-relaxed", isHindi && "font-hindi")}>
                    {card.description}
                  </p>
                </div>
                {allowed && (
                  <div className="flex items-center gap-1 text-xs font-medium text-primary">
                    {t.staffPortal.open}
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                  </div>
                )}
              </CardContent>
            </Card>
          );

          return allowed ? (
            <Link key={key} href={href} className="block h-full">
              {inner}
            </Link>
          ) : (
            <div key={key} aria-disabled className="h-full">
              {inner}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function StaffPortalPage() {
  return (
    <AdminGuard portal="hub">
      <StaffPortalInner />
    </AdminGuard>
  );
}
