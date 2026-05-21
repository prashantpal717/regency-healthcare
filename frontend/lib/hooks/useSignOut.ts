/**
 * Centralised sign-out flow.
 *
 * Always do three things, in this order:
 *   1. Hit `POST /api/auth/logout` to revoke the refresh token server-side
 *      (allow-listed in Redis; the call removes it + blacklists it).
 *   2. Clear all local auth state via the Zustand store (`clearAuth`).
 *   3. Redirect the user to a sane next URL (defaults to `/portal/login`).
 *
 * The network call is fire-and-forget — if it fails (offline, server
 * down) the user is still signed out locally, which is the safer default.
 *
 * Usage:
 *   const signOut = useSignOut();
 *   <button onClick={() => signOut()}>Sign out</button>
 *   // or with an override redirect:
 *   <button onClick={() => signOut("/staff-login")}>Sign out</button>
 */

"use client";

import { useCallback } from "react";
import { useRouter } from "next/navigation";

import { useAppStore } from "@/lib/store";
import { patientAuthApi } from "@/lib/api";

export function useSignOut(defaultRedirect = "/portal/login") {
  const router = useRouter();
  const refreshToken = useAppStore((s) => s.refreshToken);
  const clearAuth = useAppStore((s) => s.clearAuth);

  return useCallback(
    async (redirect?: string) => {
      // Fire-and-forget — local clear should happen even if the server is
      // unreachable, otherwise the user is stuck "signed in" forever.
      if (refreshToken) {
        await patientAuthApi.logout(refreshToken);
      }
      clearAuth();
      router.replace(redirect ?? defaultRedirect);
    },
    [refreshToken, clearAuth, router, defaultRedirect],
  );
}
