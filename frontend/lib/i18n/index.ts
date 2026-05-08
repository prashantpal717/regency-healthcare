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
