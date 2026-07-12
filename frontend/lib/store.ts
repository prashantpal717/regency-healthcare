/**
 * Global client-side application store (Zustand + persist).
 *
 * Holds the user's authentication state, locale preference, and a small
 * piece of UI state (the Aria chatbot's open/closed flag) that needs to
 * live above the React tree so any component can read or toggle it.
 *
 * Persistence
 * -----------
 * The `persist` middleware mirrors a whitelist of fields to `localStorage`
 * under the key `regency-app`. The whitelist (see `partialize` below) is
 * deliberately narrow — only fields that should survive a refresh are
 * kept. Volatile UI state like `isAriaOpen` is *not* persisted.
 *
 * Auth model
 * ----------
 * The store carries the bearer token plus a small set of identity hints
 * used by the UI (display name, username, mobile, patientId, role). It
 * does **not** decode the token — that's the API layer's responsibility.
 *
 * - Patient sign-in (`/api/auth/otp/verify`) populates `mobile`, `patientId`,
 *   and `role: "patient"`.
 * - Staff sign-in (`/api/auth/staff/login`) populates `username`,
 *   `displayName`, and a staff `role`.
 * - `setAuth(partial)` always wipes the previous identity before applying
 *   the new fields. This guarantees a patient can't keep stale staff fields
 *   (or vice versa) when the same browser switches accounts.
 *
 * Usage
 * -----
 * ```tsx
 * const token = useAppStore((s) => s.token);
 * const setAuth = useAppStore((s) => s.setAuth);
 * setAuth({ token: "...", role: "patient", patientId: "..." });
 * ```
 */

"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Language } from "@/lib/i18n";

/** All staff-side roles. Extend here when adding a new staff portal. */
export type StaffRole =
  | "admin"
  | "doctor"
  | "pharmacist"
  | "nurse"
  | "front_desk"
  // Billing & Payments programme (Epic E2+).
  | "finance"
  | "billing_exec"
  | "cashier"
  // Lab & Pathology portal (M19.11).
  | "lab_technician"
  | "pathologist"
  // Employee / HR & Workforce ERP portal (HR programme S0).
  | "employee"
  | "hr_manager"
  | "payroll_admin"
  // Blood Bank portal (Phase 1).
  | "blood_bank_technician"
  | "blood_bank_officer"
  // Inventory portal (Phase 1) — general non-drug supply chain.
  | "inventory_manager"
  | "store_keeper"
  | "procurement_officer"
  // AI Analytics platform (leadership chat) — dedicated narrow identity.
  | "leadership_analytics"
  // Aria-Voice Command Centre — monitors AI-handled calls (live + history +
  // analytics + agent health). Narrow ops identity, not broad admin.
  | "command_centre"
  // IPD portal (Phase 2) — admission desk, bed ops, discharge machine.
  | "ipd_coordinator"
  | "housekeeping";

/** Every role the app understands. `patient` is the only non-staff role. */
export type AppRole = "patient" | StaffRole;

/**
 * Authentication-adjacent state. Kept as its own interface so we can wipe
 * just the auth portion (via `EMPTY_AUTH`) without disturbing language /
 * UI flags.
 */
interface AuthState {
  /** Bearer JWT — sent on every authenticated fetch. `null` when signed out. */
  token: string | null;
  /** Long-lived refresh token. Patient flow only; staff flow leaves it null. */
  refreshToken: string | null;
  /** Patient profile UUID — only populated for `role === "patient"`. */
  patientId: string | null;
  /** Doctor profile UUID — only populated for `role === "doctor"`. */
  doctorId: string | null;
  /** Mobile used for OTP login — patient flow only. */
  mobile: string | null;
  /** Staff handle (e.g. `drsharma`) — staff flow only. */
  username: string | null;
  /** Friendly name shown in the UI (`Dr. Priya Sharma`). */
  displayName: string | null;
  /** Active role — drives `<AdminGuard>` / `<DoctorGuard>` decisions. */
  role: AppRole | null;
}

/** Full store shape: auth + UI prefs + actions. */
interface AppState extends AuthState {
  language: Language;
  setLanguage: (lang: Language) => void;
  /**
   * Replace auth fields. Always wipes the previous auth identity first,
   * so a patient → staff (or staff → patient) transition cannot leak
   * stale fields like `patientId` or `username`.
   */
  setAuth: (auth: Partial<AuthState>) => void;
  /** Sign out — clears every auth field. Language and UI flags are kept. */
  clearAuth: () => void;
  /** Aria chatbot panel open/closed (UI state, not persisted). */
  isAriaOpen: boolean;
  setAriaOpen: (open: boolean) => void;

  /**
   * Caregiver "acting-for" context — `null` means the user is acting as
   * themselves. When non-null, every caregiver-aware page renders the
   * dependent's data and the header chip shows "Managing X".
   *
   * Persisted to sessionStorage (not the main localStorage) so the
   * context resets when the tab closes — matches the spec's 30-minute
   * inactivity rule (§6.4) without us tracking idle timers.
   */
  activeDependentId: string | null;
  activeDependentName: string | null;
  setActiveDependent: (dep: { id: string; name: string } | null) => void;

  /**
   * Aria "Tile" redesign (Phase 4) — solid-surface fallback for the glass
   * chat widget. Persisted like `language`: not PII, just a rendering
   * preference the patient shouldn't have to re-toggle every visit.
   * `useReducedGlass()` (`lib/hooks/useReducedGlass.ts`) also seeds this
   * to `true` once, automatically, for a low-bandwidth connection on
   * first visit — after that it's purely the user's explicit choice.
   */
  reducedGlass: boolean;
  setReducedGlass: (v: boolean) => void;

  /**
   * Flips to `true` once zustand's `persist` middleware has finished
   * reading `localStorage` on initial mount. `persist` rehydrates
   * asynchronously, so on a hard refresh `token` is briefly `null` (the
   * in-memory initial state) even when a valid token is sitting in
   * `localStorage`. Auth guards (`useRequireAuth`) must wait for this flag
   * before treating a `null` token as "signed out" — otherwise every
   * refresh briefly bounces the user to the login page. Never persisted
   * (see `partialize`) — it must start `false` on every load.
   */
  hasHydrated: boolean;
  setHasHydrated: (v: boolean) => void;
}

/** Canonical empty-auth state used by both `setAuth` and `clearAuth`. */
const EMPTY_AUTH: AuthState = {
  token: null,
  refreshToken: null,
  patientId: null,
  doctorId: null,
  mobile: null,
  username: null,
  displayName: null,
  role: null,
};

/**
 * The single Zustand store instance for the whole app. Components subscribe
 * with selectors (`useAppStore((s) => s.token)`) so re-renders only fire
 * when the selected slice actually changes.
 */
export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      language: "en",
      ...EMPTY_AUTH,
      isAriaOpen: false,
      activeDependentId: null,
      activeDependentName: null,
      reducedGlass: false,
      hasHydrated: false,

      setLanguage: (lang) => set({ language: lang }),
      setReducedGlass: (v) => set({ reducedGlass: v }),
      setHasHydrated: (v) => set({ hasHydrated: v }),
      setAuth: (auth) => set((s) => ({ ...s, ...EMPTY_AUTH, ...auth, activeDependentId: null, activeDependentName: null })),
      // Wipe caregiver context on sign-out too — auth state mirrors the
      // ``activeDependentId`` lifetime (a new login should never inherit
      // the previous user's "acting for" state).
      clearAuth: () => set({ ...EMPTY_AUTH, activeDependentId: null, activeDependentName: null }),
      setAriaOpen: (open) => set({ isAriaOpen: open }),
      setActiveDependent: (dep) => set({
        activeDependentId: dep?.id ?? null,
        activeDependentName: dep?.name ?? null,
      }),
    }),
    {
      name: "regency-app",
      // Only these fields survive a page refresh. UI flags like `isAriaOpen`
      // intentionally reset on reload.
      partialize: (s) => ({
        language: s.language,
        token: s.token,
        refreshToken: s.refreshToken,
        patientId: s.patientId,
        doctorId: s.doctorId,
        mobile: s.mobile,
        username: s.username,
        displayName: s.displayName,
        role: s.role,
        reducedGlass: s.reducedGlass,
      }),
    }
  )
);

// Signal auth guards once the localStorage read completes — see
// `hasHydrated` above for why this matters on a hard refresh.
//
// Deliberately wired here, as separate statements AFTER `useAppStore` is
// fully assigned, rather than via an `onRehydrateStorage` callback passed
// into `persist(...)` above. `persist`'s storage read can complete
// *synchronously* (localStorage is sync) during the `create()` call itself
// — before the `const useAppStore = ...` assignment finishes — so a
// callback that closes over `useAppStore` and runs from inside that same
// `create()` call throws "Cannot access 'useAppStore' before
// initialization" every time, and `hasHydrated` never flips to `true`
// (the portal is then stuck rendering nothing, forever — see incident
// 2026-07-12). `onFinishHydration` covers the async-completion case;
// the `hasHydrated()` check covers the synchronous case that already
// finished by the time we reach this line.
useAppStore.persist.onFinishHydration(() => {
  useAppStore.getState().setHasHydrated(true);
});
if (useAppStore.persist.hasHydrated()) {
  useAppStore.getState().setHasHydrated(true);
}
