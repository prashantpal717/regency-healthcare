"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Pill } from "lucide-react";

import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

// Tiny in-memory drug catalogue for the autocomplete. Real Phase 5 will
// hit Meilisearch — the API surface stays the same.
const DRUG_CATALOGUE: string[] = [
  "Amoxicillin 500mg",
  "Amlodipine 5mg",
  "Amlodipine 10mg",
  "Atorvastatin 10mg",
  "Atorvastatin 20mg",
  "Aspirin 75mg",
  "Aspirin 325mg",
  "Azithromycin 500mg",
  "Cefixime 200mg",
  "Cetirizine 10mg",
  "Clarithromycin 500mg",
  "Clopidogrel 75mg",
  "Diclofenac 50mg",
  "Doxycycline 100mg",
  "Enalapril 5mg",
  "Furosemide 40mg",
  "Glimepiride 1mg",
  "Glimepiride 2mg",
  "Ibuprofen 400mg",
  "Insulin Glargine 100 IU",
  "Levothyroxine 50mcg",
  "Lisinopril 10mg",
  "Losartan 50mg",
  "Metformin 500mg",
  "Metformin 1000mg",
  "Metoprolol 25mg",
  "Metoprolol 50mg",
  "Omeprazole 20mg",
  "Ondansetron 4mg",
  "Pantoprazole 40mg",
  "Paracetamol 500mg",
  "Paracetamol 650mg",
  "Prednisolone 10mg",
  "Ramipril 5mg",
  "Salbutamol Inhaler 100mcg",
  "Telmisartan 40mg",
  "Vitamin D3 60K IU",
  "Warfarin 2mg",
];

interface DrugSearchInputProps {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
}

/**
 * Lightweight drug autocomplete using a `<datalist>` so it works without any
 * extra package. The same component will swap to a Meilisearch-backed
 * popover in Phase 5 with no consumer-side changes.
 */
export function DrugSearchInput({ value, onChange, placeholder, disabled }: DrugSearchInputProps) {
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  // Suppress browser's autofill-suggestion blur on Firefox by signalling no autocomplete.
  const [focused, setFocused] = useState(false);

  useEffect(() => {
    if (focused && inputRef.current) {
      inputRef.current.setAttribute("autocomplete", "off");
    }
  }, [focused]);

  return (
    <div className="relative">
      <Pill
        className={cn(
          "absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 pointer-events-none",
          focused ? "text-emerald-600" : "text-muted-foreground"
        )}
        aria-hidden
      />
      <Input
        ref={inputRef}
        list={listId}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        disabled={disabled}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="pl-8 text-sm"
        spellCheck={false}
      />
      <datalist id={listId}>
        {DRUG_CATALOGUE.map((d) => (
          <option key={d} value={d} />
        ))}
      </datalist>
    </div>
  );
}
