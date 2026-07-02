"use client";

/**
 * CommandPalette — "jump anywhere" search for the unified staff shell.
 *
 * Opened from the visible search button in `StaffTopbar` (primary path for
 * non-technical staff) or with Ctrl/⌘+K (wired in `StaffShell`). Collapses
 * the commonest multi-click journey — portal → hub → other portal →
 * sub-page — into one action.
 *
 * Behaviour:
 * - Empty query: shows the current portal's pages plus the homes of every
 *   other portal the signed-in role can open.
 * - Typing: simple token matching (every word must appear in the label) —
 *   deliberately not fuzzy, so results never feel random to stressed users.
 * - Results are role-filtered through `portalAllowed`; this is UX-level
 *   only — route guards and backend role checks remain the enforcement.
 * - Full keyboard support: ↑/↓ to move, Enter to open, Esc to close;
 *   options are also plain buttons for mouse/touch.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { CornerDownLeft, LayoutGrid, Search } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import {
  ACCENTS, STAFF_PORTALS, flattenNav, portalAllowed,
  type StaffPortalDef,
} from "@/lib/staff/registry";

interface PaletteEntry {
  href: string;
  icon: LucideIcon;
  label: string;
  /** Section heading the entry renders under. */
  section: "current" | "portals";
  /** Accent icon-tile classes (from the owning portal). */
  tile: string;
}

interface CommandPaletteProps {
  portal: StaffPortalDef;
  open: boolean;
  onClose: () => void;
}

export function CommandPalette({ portal, open, onClose }: CommandPaletteProps) {
  const { t, isHindi } = useI18n();
  const router = useRouter();
  const role = useAppStore((s) => s.role);

  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // Reset per open so stale queries never greet the next invocation.
  useEffect(() => {
    if (open) {
      setQuery("");
      setIndex(0);
      // Focus after paint — the panel mounts in the same tick.
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  /** Everything reachable: current portal pages + role-allowed portals. */
  const entries = useMemo<{ base: PaletteEntry[]; searchable: PaletteEntry[] }>(() => {
    const current: PaletteEntry[] = flattenNav(portal)
      .filter((i) => i.ready !== false)
      .map((i) => ({
        href: i.href,
        icon: i.icon,
        label: i.label(t),
        section: "current",
        tile: ACCENTS[portal.accent].tileIcon,
      }));

    const otherPortals = Object.values(STAFF_PORTALS).filter(
      (p) => p.id !== portal.id && p.id !== "hub" && portalAllowed(p, role),
    );

    const portalHomes: PaletteEntry[] = otherPortals.map((p) => ({
      href: p.homeHref,
      icon: p.icon,
      label: p.name(t),
      section: "portals",
      tile: ACCENTS[p.accent].tileIcon,
    }));

    // Deep pages of other portals — only surfaced once the user types.
    const portalPages: PaletteEntry[] = otherPortals.flatMap((p) =>
      flattenNav(p)
        .filter((i) => i.ready !== false && i.href !== p.homeHref)
        .map((i) => ({
          href: i.href,
          icon: i.icon,
          label: `${p.name(t)} · ${i.label(t)}`,
          section: "portals" as const,
          tile: ACCENTS[p.accent].tileIcon,
        })),
    );

    const hub: PaletteEntry = {
      href: "/staff-portal",
      icon: LayoutGrid,
      label: t.staffShell.palette.goToHub,
      section: "portals",
      tile: ACCENTS.blue.tileIcon,
    };

    return {
      base: [...current, ...portalHomes, hub],
      searchable: [...current, ...portalHomes, ...portalPages, hub],
    };
  }, [portal, role, t]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return entries.base;
    const tokens = q.split(/\s+/);
    return entries.searchable.filter((e) => {
      const label = e.label.toLowerCase();
      return tokens.every((tok) => label.includes(tok));
    });
  }, [query, entries]);

  // Clamp the highlight when the result set shrinks.
  useEffect(() => {
    setIndex((i) => Math.min(i, Math.max(results.length - 1, 0)));
  }, [results.length]);

  if (!open) return null;

  function go(href: string) {
    onClose();
    router.push(href);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setIndex((i) => Math.min(i + 1, results.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const hit = results[index];
      if (hit) go(hit.href);
    } else if (e.key === "Escape") {
      onClose();
    }
  }

  let lastSection: PaletteEntry["section"] | null = null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center p-4 pt-[12vh] print:hidden"
      role="dialog"
      aria-modal="true"
      aria-label={t.staffShell.searchLabel}
    >
      <button
        type="button"
        aria-label={t.common.close}
        onClick={onClose}
        className="absolute inset-0 bg-slate-950/60 backdrop-blur-sm animate-in fade-in duration-150"
      />

      <div
        className={cn(
          "dark relative w-full max-w-xl overflow-hidden rounded-2xl border border-slate-700/70",
          "bg-slate-900 text-slate-100 shadow-2xl",
          "animate-in fade-in zoom-in-95 duration-150 motion-reduce:animate-none",
        )}
        onKeyDown={onKeyDown}
      >
        {/* Query row */}
        <div className="flex items-center gap-3 border-b border-white/10 px-4">
          <Search className="h-4 w-4 shrink-0 text-slate-400" aria-hidden />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setIndex(0);
            }}
            placeholder={t.staffShell.palette.placeholder}
            aria-label={t.staffShell.searchLabel}
            className={cn(
              "flex-1 bg-transparent py-3.5 text-sm text-slate-100 placeholder:text-slate-500",
              "focus:outline-none",
              isHindi && "font-hindi",
            )}
          />
          <kbd className="hidden sm:inline-flex items-center rounded border border-white/15 px-1.5 py-0.5 text-[10px] font-medium text-slate-400">
            Esc
          </kbd>
        </div>

        {/* Results */}
        <div ref={listRef} className="max-h-[50vh] overflow-y-auto p-2 [scrollbar-width:thin]" role="listbox">
          {results.length === 0 && (
            <p className={cn("px-3 py-8 text-center text-sm text-slate-500", isHindi && "font-hindi")}>
              {t.staffShell.palette.empty}
            </p>
          )}
          {results.map((entry, i) => {
            const heading =
              entry.section !== lastSection
                ? entry.section === "current"
                  ? t.staffShell.palette.thisPortal
                  : t.staffShell.palette.yourPortals
                : null;
            lastSection = entry.section;
            const Icon = entry.icon;
            const activeRow = i === index;
            return (
              <div key={`${entry.href}-${entry.label}`}>
                {heading && (
                  <p
                    className={cn(
                      "px-3 pt-3 pb-1.5 text-[10px] font-semibold tracking-[0.18em] uppercase text-slate-500",
                      isHindi && "font-hindi",
                    )}
                  >
                    {heading}
                  </p>
                )}
                <button
                  type="button"
                  role="option"
                  aria-selected={activeRow}
                  onClick={() => go(entry.href)}
                  onMouseEnter={() => setIndex(i)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition-colors",
                    activeRow ? "bg-white/10 text-slate-50" : "text-slate-300",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ring-1",
                      entry.tile,
                    )}
                  >
                    <Icon className="h-4 w-4" aria-hidden />
                  </span>
                  <span className={cn("flex-1 truncate", isHindi && "font-hindi")}>{entry.label}</span>
                  {activeRow && (
                    <CornerDownLeft className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden />
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
