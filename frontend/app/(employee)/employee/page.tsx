"use client";

/**
 * Employee Self-Service (ESS) Dashboard — /employee (HR programme S0).
 *
 * The ESS landing surface. S0 is the portal foundation: it ships the shell,
 * guard, roles and i18n, and presents the phased module roadmap so the
 * portal demos as a real product while S1+ fills in each module
 * (profile, attendance, leave, payslips, licences, roster).
 *
 * Intentionally static + i18n-driven — no network dependency — so it renders
 * identically against the real backend and under `npm run dev:mock`. The
 * `employeeApi.dashboard()` stub + its MSW handler are the seam S1 wires in.
 */

import {
  UserCircle, CalendarClock, CalendarDays, Receipt, BadgeCheck, CalendarRange,
  Sparkles, ArrowUpRight,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Card, CardContent } from "@/components/ui/card";
import { EssFeedbackCards } from "@/components/employee/EssFeedbackCards";
import { cn } from "@/lib/utils";

type ModuleKey = "profile" | "attendance" | "leave" | "payslips" | "licenses" | "roster";

const MODULES: { key: ModuleKey; icon: typeof UserCircle; status: "live" | "planned" }[] = [
  { key: "profile",    icon: UserCircle,    status: "planned" },
  { key: "attendance", icon: CalendarClock, status: "planned" },
  { key: "leave",      icon: CalendarDays,  status: "planned" },
  { key: "payslips",   icon: Receipt,       status: "planned" },
  { key: "licenses",   icon: BadgeCheck,    status: "planned" },
  { key: "roster",     icon: CalendarRange, status: "planned" },
];

export default function EmployeeDashboardPage() {
  const { t, isHindi } = useI18n();
  const d = t.employee.dashboard;
  const displayName = useAppStore((s) => s.displayName);
  const firstName = displayName ? displayName.split(" ")[0] : "";

  return (
    <div>
      {/* Welcome */}
      <div className="mb-8">
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-blue-600 mb-3">
          {t.employee.eyebrow}
        </p>
        <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {d.title}
          {firstName ? ` · ${d.welcome}, ${firstName}` : ""}
        </h1>
        <p className={cn("text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl", isHindi && "font-hindi")}>
          {d.subtitle}
        </p>
      </div>

      {/* Foundation note */}
      <div className="mb-6 flex items-start gap-2.5 rounded-lg border border-blue-500/20 bg-blue-500/5 p-3.5 text-sm text-blue-900/80">
        <Sparkles className="h-4 w-4 mt-0.5 shrink-0 text-blue-600" aria-hidden />
        <span className={cn(isHindi && "font-hindi")}>{d.foundationNote}</span>
      </div>

      {/* Feedback ecosystem Phase 3 — pending surveys + recognition feed */}
      <EssFeedbackCards />

      {/* Module roadmap */}
      <div className="grid gap-4 sm:gap-5 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
        {MODULES.map(({ key, icon: Icon, status }) => {
          const m = t.employee.modules[key];
          const isLive = status === "live";
          return (
            <Card
              key={key}
              className={cn(
                "h-full overflow-hidden ring-1 ring-border transition-all duration-300",
                isLive ? "hover:shadow-lg hover:-translate-y-0.5 cursor-pointer" : "opacity-70",
              )}
            >
              <CardContent className="p-5 flex flex-col gap-3 h-full">
                <div className="flex items-center justify-between">
                  <div className="h-11 w-11 rounded-xl flex items-center justify-center bg-gradient-to-br from-blue-500/15 to-indigo-500/5 ring-1 ring-blue-500/20">
                    <Icon className="h-5 w-5 text-blue-600" aria-hidden />
                  </div>
                  <span className={cn(
                    "text-[10px] font-medium inline-flex items-center gap-1 px-2 py-1 rounded-full",
                    isLive
                      ? "bg-emerald-500/10 text-emerald-700"
                      : "bg-muted text-muted-foreground",
                  )}>
                    {isLive ? d.statusLive : d.statusPlanned}
                  </span>
                </div>
                <div className="flex-1">
                  <h3 className={cn("font-semibold text-base mb-1", isHindi && "font-hindi")}>
                    {m.title}
                  </h3>
                  <p className={cn("text-xs text-muted-foreground leading-relaxed", isHindi && "font-hindi")}>
                    {m.description}
                  </p>
                </div>
                {isLive && (
                  <div className="flex items-center gap-1 text-xs font-medium text-blue-600">
                    {t.employee.dashboard.statusLive}
                    <ArrowUpRight className="h-3.5 w-3.5" aria-hidden />
                  </div>
                )}
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
