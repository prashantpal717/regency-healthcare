"use client";

import { useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { getT, type Language, type Translations } from "@/lib/i18n";

export function useI18n(): {
  t: Translations;
  lang: Language;
  setLang: (lang: Language) => void;
  isHindi: boolean;
} {
  const lang = useAppStore((s) => s.language);
  const setLanguage = useAppStore((s) => s.setLanguage);

  const setLang = useCallback(
    (l: Language) => {
      setLanguage(l);
      if (typeof document !== "undefined") {
        document.documentElement.lang = l;
      }
    },
    [setLanguage]
  );

  return {
    t: getT(lang),
    lang,
    setLang,
    isHindi: lang === "hi",
  };
}
