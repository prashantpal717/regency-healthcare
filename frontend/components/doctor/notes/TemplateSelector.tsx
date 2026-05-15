/**
 * Specialty clinical-template picker for the SOAP editor.
 *
 * A compact floating panel triggered by a "Templates" button inside the
 * SOAP editor toolbar. Fetches all 29+ templates from
 * `GET /api/doctor/templates` (React Query), supports full-text search and
 * per-specialty filtering, then confirms before overwriting the draft.
 *
 * The doctor must confirm ("Apply") before the selected template is applied —
 * the confirmation step prevents accidental draft overwrites.
 *
 * All text comes from `t.doctor.templates` so EN/HI is covered from day 1.
 *
 * Props
 * -----
 * `onApply(template)` — called after confirmation; the parent SOAPEditor
 *   replaces its four draft fields with the template content.
 * `disabled` — mirrors the editor's busy state so the button is locked
 *   during save/sign mutations.
 */

"use client";

import { useState, useRef, useEffect } from "react";
import { LayoutTemplate, Search, ChevronRight, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import { doctorApi, type ClinicalTemplate, type TemplateSpecialty } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

// ── specialty display map ────────────────────────────────────────────────────

const SPECIALTY_LABELS: Record<TemplateSpecialty, string> = {
  GENERAL:          "General",
  CARDIOLOGY:       "Cardiology",
  GENERAL_MEDICINE: "General Medicine",
  ORTHOPAEDICS:     "Orthopaedics",
  PAEDIATRICS:      "Paediatrics",
  OBSTETRICS:       "Obstetrics",
  NEUROLOGY:        "Neurology",
  GASTROENTEROLOGY: "Gastroenterology",
  PULMONOLOGY:      "Pulmonology",
  ENDOCRINOLOGY:    "Endocrinology",
  NEPHROLOGY:       "Nephrology",
  ONCOLOGY:         "Oncology",
  OPHTHALMOLOGY:    "Ophthalmology",
  ENT:              "ENT",
  DERMATOLOGY:      "Dermatology",
  PSYCHIATRY:       "Psychiatry",
  EMERGENCY:        "Emergency",
};

// ── component ─────────────────────────────────────────────────────────────────

interface TemplateSelectorProps {
  onApply: (template: ClinicalTemplate) => void;
  disabled?: boolean;
}

export function TemplateSelector({ onApply, disabled }: TemplateSelectorProps) {
  const { t } = useI18n();
  const [panelOpen, setPanelOpen] = useState(false);
  const [confirmTemplate, setConfirmTemplate] = useState<ClinicalTemplate | null>(null);
  const [search, setSearch] = useState("");
  const [filterSpecialty, setFilterSpecialty] = useState<TemplateSpecialty | "ALL">("ALL");
  const containerRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const { data: templates = [], isLoading } = useQuery({
    queryKey: ["doctor", "templates"],
    queryFn: () => doctorApi.listTemplates(),
    staleTime: 5 * 60_000,
  });

  // Focus search when panel opens
  useEffect(() => {
    if (panelOpen) {
      setTimeout(() => searchRef.current?.focus(), 60);
    }
  }, [panelOpen]);

  // Close on outside click
  useEffect(() => {
    if (!panelOpen) return;
    function handle(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setPanelOpen(false);
      }
    }
    document.addEventListener("mousedown", handle);
    return () => document.removeEventListener("mousedown", handle);
  }, [panelOpen]);

  // Close on Escape
  useEffect(() => {
    if (!panelOpen) return;
    function handle(e: KeyboardEvent) {
      if (e.key === "Escape") setPanelOpen(false);
    }
    document.addEventListener("keydown", handle);
    return () => document.removeEventListener("keydown", handle);
  }, [panelOpen]);

  // Unique specialties present in loaded templates
  const specialties = Array.from(
    new Set(templates.map((t) => t.specialty))
  ).sort() as TemplateSpecialty[];

  // Filtered list
  const filtered = templates.filter((tpl) => {
    const matchSpecialty = filterSpecialty === "ALL" || tpl.specialty === filterSpecialty;
    const q = search.toLowerCase();
    const matchSearch =
      !q ||
      tpl.name.toLowerCase().includes(q) ||
      tpl.description.toLowerCase().includes(q) ||
      tpl.specialty.toLowerCase().includes(q);
    return matchSpecialty && matchSearch;
  });

  function handleSelect(tpl: ClinicalTemplate) {
    setPanelOpen(false);
    setConfirmTemplate(tpl);
  }

  function handleConfirm() {
    if (!confirmTemplate) return;
    onApply(confirmTemplate);
    setConfirmTemplate(null);
    setSearch("");
    setFilterSpecialty("ALL");
  }

  return (
    <>
      <div ref={containerRef} className="relative">
        {/* Trigger button */}
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled}
          onClick={() => setPanelOpen((v) => !v)}
          className="h-8 text-xs gap-1.5"
          aria-haspopup="true"
          aria-expanded={panelOpen}
        >
          <LayoutTemplate className="h-3.5 w-3.5" aria-hidden />
          {t.doctor.templates.buttonLabel}
        </Button>

        {/* Floating panel */}
        {panelOpen && (
          <div
            className={cn(
              "absolute left-0 top-full mt-2 z-50",
              "w-80 sm:w-[420px] rounded-xl border bg-popover shadow-lg overflow-hidden"
            )}
            role="dialog"
            aria-label={t.doctor.templates.panelTitle}
          >
            {/* Panel header */}
            <div className="flex items-center justify-between px-4 py-3 border-b">
              <p className="text-sm font-semibold">{t.doctor.templates.panelTitle}</p>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setPanelOpen(false)}
                aria-label={t.common.close}
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </Button>
            </div>

            {/* Search */}
            <div className="px-3 py-2 border-b">
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                <input
                  ref={searchRef}
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder={t.doctor.templates.searchPlaceholder}
                  className={cn(
                    "w-full pl-8 pr-3 py-1.5 text-sm rounded-md border bg-background",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  )}
                />
              </div>
            </div>

            {/* Specialty filter chips */}
            {specialties.length > 0 && (
              <div className="px-3 py-2 border-b flex flex-wrap gap-1 overflow-x-auto">
                <button
                  onClick={() => setFilterSpecialty("ALL")}
                  className={cn(
                    "rounded-full px-2.5 py-0.5 text-[11px] font-medium border transition-colors",
                    filterSpecialty === "ALL"
                      ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700"
                      : "border-border text-muted-foreground hover:border-emerald-500/30 hover:text-emerald-700"
                  )}
                >
                  {t.doctor.templates.allSpecialties}
                </button>
                {specialties.map((sp) => (
                  <button
                    key={sp}
                    onClick={() => setFilterSpecialty(sp === filterSpecialty ? "ALL" : sp)}
                    className={cn(
                      "rounded-full px-2.5 py-0.5 text-[11px] font-medium border transition-colors",
                      filterSpecialty === sp
                        ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700"
                        : "border-border text-muted-foreground hover:border-emerald-500/30 hover:text-emerald-700"
                    )}
                  >
                    {SPECIALTY_LABELS[sp] ?? sp}
                  </button>
                ))}
              </div>
            )}

            {/* Template list */}
            <div className="max-h-64 overflow-y-auto divide-y divide-border">
              {isLoading ? (
                <div className="flex items-center justify-center py-8">
                  <div className="h-5 w-5 rounded-full border-2 border-emerald-500 border-t-transparent animate-spin" />
                </div>
              ) : filtered.length === 0 ? (
                <div className="py-8 text-center">
                  <p className="text-sm text-muted-foreground">
                    {t.doctor.templates.emptySearch}
                  </p>
                </div>
              ) : (
                filtered.map((tpl) => (
                  <button
                    key={tpl.id}
                    onClick={() => handleSelect(tpl)}
                    className="w-full flex items-start gap-3 px-4 py-3 text-left hover:bg-accent/60 transition-colors group"
                  >
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="text-sm font-medium truncate">{tpl.name}</p>
                        <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                          {SPECIALTY_LABELS[tpl.specialty] ?? tpl.specialty}
                        </span>
                      </div>
                      <p className="text-xs text-muted-foreground mt-0.5 line-clamp-2">
                        {tpl.description}
                      </p>
                    </div>
                    <ChevronRight
                      className="h-4 w-4 shrink-0 mt-0.5 text-muted-foreground group-hover:text-foreground transition-colors"
                      aria-hidden
                    />
                  </button>
                ))
              )}
            </div>
          </div>
        )}
      </div>

      {/* Confirm-overwrite dialog */}
      <Dialog open={!!confirmTemplate} onOpenChange={(v) => !v && setConfirmTemplate(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>{t.doctor.templates.confirmTitle}</DialogTitle>
            <DialogDescription>
              {t.doctor.templates.confirmBody}
            </DialogDescription>
          </DialogHeader>
          {confirmTemplate && (
            <div className="rounded-lg border bg-muted/30 px-3 py-2 text-sm">
              <p className="font-semibold">{confirmTemplate.name}</p>
              <p className="text-xs text-muted-foreground mt-0.5">
                {SPECIALTY_LABELS[confirmTemplate.specialty] ?? confirmTemplate.specialty}
              </p>
            </div>
          )}
          <DialogFooter className="gap-2">
            <Button variant="ghost" onClick={() => setConfirmTemplate(null)}>
              {t.doctor.templates.cancel}
            </Button>
            <Button
              onClick={handleConfirm}
              className="bg-emerald-600 hover:bg-emerald-700"
            >
              {t.doctor.templates.confirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
