/**
 * Patient-portal auth hook.
 *
 * Redirects unauthenticated visitors to the patient login page. Used by
 * pages inside the `(portal)` route group. Returns `{ isAuthenticated }`
 * so callers can conditionally render a loading state.
 *
 * For staff routes, use `<AdminGuard>` or `<DoctorGuard>` instead — they
 * handle role checks and portal-context redirects.
 */

"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAppStore } from "@/lib/store";

export function useRequireAuth(redirectTo = "/portal/login") {
  const token = useAppStore((s) => s.token);
  const router = useRouter();

  useEffect(() => {
    if (!token) {
      router.replace(redirectTo);
    }
  }, [token, router, redirectTo]);

  return { isAuthenticated: !!token };
}
