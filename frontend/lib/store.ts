"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Language } from "@/lib/i18n";

export type StaffRole = "admin" | "doctor" | "pharmacist";
export type AppRole = "patient" | StaffRole;

interface AuthState {
  token: string | null;
  patientId: string | null;
  mobile: string | null;
  username: string | null;
  displayName: string | null;
  role: AppRole | null;
}

interface AppState extends AuthState {
  language: Language;
  setLanguage: (lang: Language) => void;
  setAuth: (auth: Partial<AuthState>) => void;
  clearAuth: () => void;
  isAriaOpen: boolean;
  setAriaOpen: (open: boolean) => void;
}

const EMPTY_AUTH: AuthState = {
  token: null,
  patientId: null,
  mobile: null,
  username: null,
  displayName: null,
  role: null,
};

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      language: "en",
      ...EMPTY_AUTH,
      isAriaOpen: false,

      setLanguage: (lang) => set({ language: lang }),
      setAuth: (auth) => set((s) => ({ ...s, ...EMPTY_AUTH, ...auth })),
      clearAuth: () => set({ ...EMPTY_AUTH }),
      setAriaOpen: (open) => set({ isAriaOpen: open }),
    }),
    {
      name: "regency-app",
      partialize: (s) => ({
        language: s.language,
        token: s.token,
        patientId: s.patientId,
        mobile: s.mobile,
        username: s.username,
        displayName: s.displayName,
        role: s.role,
      }),
    }
  )
);
