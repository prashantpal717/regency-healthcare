/**
 * i18n barrel — language types, dictionaries, and the `getT()` resolver.
 *
 * Exports:
 * - `Language` — `"en" | "hi"`.
 * - `Translations` — the full dictionary shape (derived from `en.ts`).
 * - `getT(lang)` — returns the matching dictionary.
 * - Raw `en` and `hi` objects for direct access (e.g. in MSW handlers).
 *
 * Every user-facing string must exist in both `en.ts` and `hi.ts`. A
 * missing key surfaces as `undefined` in the UI — easy to spot in QA.
 */

"use client";

import { en } from "./en";
import { hi } from "./hi";

export type Language = "en" | "hi";
export type { Translations } from "./en";

export const translations = { en, hi } as const;

export function getT(lang: Language) {
  return translations[lang];
}

export { en, hi };
