"use client";

import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { Languages } from "lucide-react";

export function LanguageToggle() {
  const { lang, setLang, t } = useI18n();

  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() => setLang(lang === "en" ? "hi" : "en")}
      aria-label={t.a11y.toggleLanguage}
      className="gap-1.5 font-medium"
    >
      <Languages className="h-4 w-4" aria-hidden />
      <span>{lang === "en" ? "हिंदी" : "English"}</span>
    </Button>
  );
}
