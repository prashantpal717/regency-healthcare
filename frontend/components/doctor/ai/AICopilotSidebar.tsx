"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, Pill, Sparkles, User } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { PatientBriefStream } from "./PatientBriefStream";
import { DrugInteractionPanel } from "./DrugInteractionPanel";

interface AICopilotSidebarProps {
  patientId: string;
  chiefComplaint?: string;
  className?: string;
}

type SectionKey = "brief" | "drugs";

/**
 * Right-docked context-aware AI panel.
 *
 * Layout:
 *   ┌────────────────────────────┐
 *   │ ✨ AI Co-Pilot             │
 *   │ ─────────────────────────  │
 *   │ ▸ Patient Brief (open)     │
 *   │   [streamed text]          │
 *   │ ─────────────────────────  │
 *   │ ▸ Drug Interactions        │
 *   │   [collapsible]            │
 *   └────────────────────────────┘
 */
export function AICopilotSidebar({ patientId, chiefComplaint, className }: AICopilotSidebarProps) {
  const { t } = useI18n();
  const [open, setOpen] = useState<Record<SectionKey, boolean>>({
    brief: true,
    drugs: false,
  });

  const toggle = (key: SectionKey) =>
    setOpen((s) => ({ ...s, [key]: !s[key] }));

  return (
    <Card className={cn("bg-gradient-to-b from-primary/5 to-background ring-1 ring-primary/10", className)}>
      <CardContent className="p-4 sm:p-5 space-y-4">
        {/* Header */}
        <div className="flex items-start gap-2">
          <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
            <Sparkles className="h-4 w-4 text-primary" aria-hidden />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">{t.doctor.ai.title}</p>
            <p className="text-[11px] text-muted-foreground leading-snug">
              {t.doctor.ai.subtitle}
            </p>
          </div>
        </div>

        {/* Patient brief */}
        <SectionShell
          icon={User}
          title={t.doctor.ai.brief.title}
          isOpen={open.brief}
          onToggle={() => toggle("brief")}
        >
          {open.brief && (
            <PatientBriefStream patientId={patientId} chiefComplaint={chiefComplaint} />
          )}
        </SectionShell>

        {/* Drug interactions */}
        <SectionShell
          icon={Pill}
          title={t.doctor.ai.drugs.title}
          isOpen={open.drugs}
          onToggle={() => toggle("drugs")}
        >
          {open.drugs && <DrugInteractionPanel patientId={patientId} />}
        </SectionShell>
      </CardContent>
    </Card>
  );
}

interface SectionShellProps {
  icon: typeof User;
  title: string;
  isOpen: boolean;
  onToggle: () => void;
  children?: React.ReactNode;
}

function SectionShell({ icon: Icon, title, isOpen, onToggle, children }: SectionShellProps) {
  return (
    <div className="border-t pt-3">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={isOpen}
        className="w-full flex items-center justify-between gap-2 text-left"
      >
        <span className="inline-flex items-center gap-2 text-sm font-semibold">
          <Icon className="h-3.5 w-3.5 text-primary" aria-hidden />
          {title}
        </span>
        {isOpen ? (
          <ChevronDown className="h-4 w-4 text-muted-foreground" aria-hidden />
        ) : (
          <ChevronRight className="h-4 w-4 text-muted-foreground" aria-hidden />
        )}
      </button>
      {isOpen && <div className="mt-3">{children}</div>}
    </div>
  );
}
