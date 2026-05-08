"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Language } from "@/lib/i18n";

interface AuthState {
  token: string | null;
  patientId: string | null;
  mobile: string | null;
  role: "patient" | "doctor" | "admin" | null;
}

interface AppState extends AuthState {
  language: Language;
  setLanguage: (lang: Language) => void;
  setAuth: (auth: AuthState) => void;
  clearAuth: () => void;
  isAriaOpen: boolean;
  setAriaOpen: (open: boolean) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      language: "en",
      token: null,
      patientId: null,
      mobile: null,
      role: null,
      isAriaOpen: false,

      setLanguage: (lang) => set({ language: lang }),
      setAuth: (auth) => set(auth),
      clearAuth: () =>
        set({ token: null, patientId: null, mobile: null, role: null }),
      setAriaOpen: (open) => set({ isAriaOpen: open }),
    }),
    {
      name: "regency-app",
      partialize: (s) => ({
        language: s.language,
        token: s.token,
        patientId: s.patientId,
        mobile: s.mobile,
        role: s.role,
      }),
    }
  )
);
