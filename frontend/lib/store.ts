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
export type StaffRole = "admin" | "doctor" | "pharmacist" | "nurse";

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
   * Optional one-shot intent to perform when Aria opens. Set by site CTAs
   * (e.g. "Book Appointment") that want Aria to land directly in a flow
   * instead of the default chat surface. Consumed and cleared by
   * `AriaChat` on mount so the next open starts fresh.
   *
   * - `"booking"` → show the inline DPDP consent (if not yet given) and
   *   then the in-chat BookingFlow.
   * - `null`      → default chat surface.
   */
  ariaInitialAction: "booking" | null;
  /** Open Aria and queue the booking flow (with consent gate first). */
  openAriaWithBooking: () => void;
  /** Clear the queued intent — `AriaChat` calls this after consuming it. */
  clearAriaInitialAction: () => void;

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
      ariaInitialAction: null,
      activeDependentId: null,
      activeDependentName: null,

      setLanguage: (lang) => set({ language: lang }),
      setAuth: (auth) => set((s) => ({ ...s, ...EMPTY_AUTH, ...auth, activeDependentId: null, activeDependentName: null })),
      // Wipe caregiver context on sign-out too — auth state mirrors the
      // ``activeDependentId`` lifetime (a new login should never inherit
      // the previous user's "acting for" state).
      clearAuth: () => set({ ...EMPTY_AUTH, activeDependentId: null, activeDependentName: null }),
      setAriaOpen: (open) => set({ isAriaOpen: open }),
      // One-shot setter — opens Aria AND queues the booking intent so the
      // chat panel renders consent first, then BookingFlow.
      openAriaWithBooking: () => set({ isAriaOpen: true, ariaInitialAction: "booking" }),
      clearAriaInitialAction: () => set({ ariaInitialAction: null }),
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
      }),
    }
  )
);
