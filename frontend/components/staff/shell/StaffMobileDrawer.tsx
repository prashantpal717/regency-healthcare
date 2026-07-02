"use client";

/**
 * StaffMobileDrawer — the <lg replacement for the sidebar rail.
 *
 * A left slide-over with the exact same dark-rail styling and grouped nav
 * as `StaffSidebar`, so the mobile experience is the desktop experience —
 * no second navigation model to learn. Replaces the old horizontal pill
 * strips, which truncated long nav trees (HR has 18 destinations).
 *
 * Behaviour:
 * - Backdrop click and the ✕ button close it; `StaffShell` also closes it
 *   on Escape and on every route change.
 * - Locked (`ready: false`) modules render disabled with a lock, matching
 *   the rail.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutGrid, Lock, X } from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import { ACCENTS, isActivePath, type StaffPortalDef } from "@/lib/staff/registry";

interface StaffMobileDrawerProps {
  portal: StaffPortalDef;
  open: boolean;
  onClose: () => void;
}

export function StaffMobileDrawer({ portal, open, onClose }: StaffMobileDrawerProps) {
  const { t, isHindi } = useI18n();
  const pathname = usePathname();
  const a = ACCENTS[portal.accent];

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 lg:hidden print:hidden" role="dialog" aria-modal="true">
      {/* Backdrop */}
      <button
        type="button"
        aria-label={t.staffShell.sidebar.closeMenu}
        onClick={onClose}
        className="absolute inset-0 bg-slate-950/60 backdrop-blur-sm animate-in fade-in duration-150"
      />

      {/* Panel — same visual language as the desktop rail. */}
      <div
        className={cn(
          "dark absolute inset-y-0 left-0 flex w-80 max-w-[85vw] flex-col",
          "bg-slate-950 text-slate-100 border-r border-slate-800 shadow-2xl",
          "animate-in slide-in-from-left duration-200 motion-reduce:animate-none",
        )}
      >
        <div className="relative flex items-center gap-3 border-b border-white/10 p-4">
          <div
            aria-hidden
            className={cn(
              "pointer-events-none absolute inset-x-0 top-0 h-24 bg-gradient-to-b to-transparent opacity-60",
              a.railGlow,
            )}
          />
          <LogoMark size="sm" />
          <div className="relative min-w-0 flex-1">
            <LogoText size="md" tagline={false} />
            <p
              className={cn(
                "text-[9px] font-semibold tracking-[0.18em] uppercase mt-1 truncate",
                a.railEyebrow,
                isHindi && "font-hindi",
              )}
            >
              {portal.name(t)}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.staffShell.sidebar.closeMenu}
            className="relative inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:text-slate-100 hover:bg-white/10 transition-colors"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        <nav
          aria-label={t.staffShell.sidebar.navigation}
          className="flex-1 overflow-y-auto px-3 py-4 space-y-5 [scrollbar-width:thin]"
        >
          {portal.nav.map((group, gi) => (
            <div key={gi}>
              {group.label && (
                <p
                  className={cn(
                    "px-3 mb-1.5 text-[10px] font-semibold tracking-[0.18em] uppercase text-slate-500",
                    isHindi && "font-hindi",
                  )}
                >
                  {group.label(t)}
                </p>
              )}
              <div className="space-y-0.5">
                {group.items.map(({ href, icon: Icon, label, exact, ready }) => {
                  const text = label(t);
                  if (ready === false) {
                    return (
                      <div
                        key={href}
                        aria-disabled
                        className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-slate-600"
                      >
                        <Icon className="h-4 w-4 shrink-0" aria-hidden />
                        <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>{text}</span>
                        <Lock className="h-3 w-3 shrink-0" aria-hidden />
                      </div>
                    );
                  }
                  const active = isActivePath(pathname, href, exact);
                  return (
                    <Link
                      key={href}
                      href={href}
                      onClick={onClose}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                        active ? a.railActive : "text-slate-400 hover:text-slate-100 hover:bg-white/5",
                      )}
                    >
                      {active && (
                        <span
                          aria-hidden
                          className={cn(
                            "absolute left-0 top-1/2 -translate-y-1/2 h-5 w-1 rounded-r-full",
                            a.railIndicator,
                          )}
                        />
                      )}
                      <Icon className="h-4 w-4 shrink-0" aria-hidden />
                      <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>{text}</span>
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-white/10 p-3">
          <Link
            href="/staff-portal"
            onClick={onClose}
            className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-slate-400 hover:text-slate-100 hover:bg-white/5 transition-colors"
          >
            <LayoutGrid className="h-4 w-4 shrink-0" aria-hidden />
            <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>
              {t.staffShell.sidebar.allPortals}
            </span>
          </Link>
        </div>
      </div>
    </div>
  );
}
