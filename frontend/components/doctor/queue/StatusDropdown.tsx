"use client";

import { Check, ChevronDown } from "lucide-react";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";
import type { QueueStatus } from "@/lib/api";

const ALL_STATUSES: QueueStatus[] = ["WAITING", "ARRIVED", "IN_CONSULT", "DONE", "NO_SHOW"];

const STATUS_PILL: Record<QueueStatus, string> = {
  WAITING:    "bg-slate-100 text-slate-700",
  ARRIVED:    "bg-blue-100 text-blue-700",
  IN_CONSULT: "bg-emerald-100 text-emerald-800",
  DONE:       "bg-zinc-100 text-zinc-600",
  NO_SHOW:    "bg-rose-100 text-rose-700",
};

interface StatusDropdownProps {
  value: QueueStatus;
  onChange: (next: QueueStatus) => void;
  disabled?: boolean;
}

export function StatusDropdown({ value, onChange, disabled }: StatusDropdownProps) {
  const { t } = useI18n();
  return (
    <Select value={value} onValueChange={(v) => onChange(v as QueueStatus)} disabled={disabled}>
      <SelectTrigger
        className={cn(
          "h-7 px-2.5 py-0 gap-1 text-xs font-semibold border-0 rounded-full w-auto min-w-[7rem]",
          STATUS_PILL[value]
        )}
        aria-label={t.doctor.queue.changeStatus}
      >
        <SelectValue />
        <ChevronDown className="h-3 w-3 opacity-60" aria-hidden />
      </SelectTrigger>
      <SelectContent>
        {ALL_STATUSES.map((s) => (
          <SelectItem key={s} value={s} className="text-xs">
            <span className="inline-flex items-center gap-2">
              {value === s ? <Check className="h-3 w-3" aria-hidden /> : <span className="w-3" />}
              {t.doctor.queue.status[s]}
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
