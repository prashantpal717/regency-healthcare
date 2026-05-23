"use client";

/**
 * LanguageSelector — compact pill picker for the Aria header.
 *
 * Six languages mirror what the backend prompts / templates support
 * (English, Hindi, Tamil, Telugu, Bengali, Marathi). Changes propagate
 * immediately so the very next message — and its STT recogniser language
 * — uses the new locale.
 */

import { useCallback } from "react";
import { Globe } from "lucide-react";
import { cn } from "@/lib/utils";

export const ARIA_LANGUAGES: { code: string; label: string }[] = [
  { code: "en", label: "EN" },
  { code: "hi", label: "HI" },
  { code: "ta", label: "TA" },
  { code: "te", label: "TE" },
  { code: "bn", label: "BN" },
  { code: "mr", label: "MR" },
];

export function LanguageSelector({
  value,
  onChange,
}: {
  value: string;
  onChange: (code: string) => void;
}) {
  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLSelectElement>) => onChange(e.target.value),
    [onChange],
  );

  return (
    <label className={cn(
      "inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px]",
      "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300",
      "ring-1 ring-cyan-300/40 hover:bg-cyan-500/20 transition-colors",
    )}>
      <Globe className="h-2.5 w-2.5 opacity-80" aria-hidden />
      <select
        value={value}
        onChange={handleChange}
        aria-label="Language"
        className="bg-transparent text-[10px] font-bold focus:outline-none cursor-pointer pr-0.5"
      >
        {ARIA_LANGUAGES.map((lang) => (
          <option key={lang.code} value={lang.code} className="text-foreground">
            {lang.label}
          </option>
        ))}
      </select>
    </label>
  );
}
