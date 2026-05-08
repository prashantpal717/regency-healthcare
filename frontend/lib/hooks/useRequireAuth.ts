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
