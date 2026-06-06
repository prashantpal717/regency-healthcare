"use client";

/**
 * Employee Self-Service (ESS) portal route guard (HR programme S0).
 *
 * Renders children only for internal staff identities that may reach the
 * ESS surface: `employee`, `hr_manager`, `payroll_admin`, or `admin`
 * (admins can oversee). All other roles (including patients) are redirected
 * to /staff-login?portal=employee so the login page shows the right branding.
 *
 * Mirrors the FrontDeskGuard pattern: returns `null` until the persisted
 * Zustand store has hydrated to avoid a blank-flash, then either renders the
 * page or bounces to login with the original path preserved in `next`.
 */

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAppStore } from "@/lib/store";

const ALLOWED = ["employee", "hr_manager", "payroll_admin", "admin"];

interface EmployeeGuardProps {
  children: React.ReactNode;
}

export function EmployeeGuard({ children }: EmployeeGuardProps) {
  const router = useRouter();
  const pathname = usePathname();
  const role = useAppStore((s) => s.role);
  const token = useAppStore((s) => s.token);

  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);

  const isAllowed = !!token && !!role && ALLOWED.includes(role);

  useEffect(() => {
    if (!hydrated || isAllowed) return;
    const next = encodeURIComponent(pathname || "/employee");
    const reason = token ? "expired" : "auth";
    router.replace(`/staff-login?next=${next}&reason=${reason}&portal=employee`);
  }, [hydrated, isAllowed, token, pathname, router]);

  if (!hydrated || !isAllowed) return null;
  return <>{children}</>;
}
