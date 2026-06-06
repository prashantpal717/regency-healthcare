"use client";

/**
 * Payroll route guard (HR programme S0 — foundation for S1/S3/S4 payroll pages).
 *
 * Renders children only for `payroll_admin`, `finance` (shared with the
 * billing programme), or `admin`. Salary structures, payroll runs and
 * statutory outputs land from S3 onward; this guard exists now so those pages
 * have a gate to wrap. All other roles are redirected to
 * /staff-login?portal=employee.
 *
 * Mirrors the EmployeeGuard / FrontDeskGuard hydration pattern.
 */

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAppStore } from "@/lib/store";

const ALLOWED = ["payroll_admin", "finance", "admin"];

interface PayrollGuardProps {
  children: React.ReactNode;
}

export function PayrollGuard({ children }: PayrollGuardProps) {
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
