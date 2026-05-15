/**
 * Internationalisation hook — the only i18n API components should use.
 *
 * Returns the full translation dictionary `t`, the active language code,
 * a `setLang` callback, and an `isHindi` convenience boolean.
 *
 * Language is stored in Zustand (persisted to localStorage) so it
 * survives page reloads. `setLang` also updates `document.documentElement.lang`
 * for screen-reader accessibility.
 *
 * @example
 * ```tsx
 * const { t, setLang, isHindi } = useI18n();
 * return <h1>{t.home.hero.title}</h1>;
 * ```
 */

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
