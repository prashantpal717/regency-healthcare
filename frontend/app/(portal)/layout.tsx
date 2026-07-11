"use client";

import { usePathname } from "next/navigation";

import { PatientShell } from "@/components/patient/shell/PatientShell";

/**
 * Layout for the (portal) route group.
 *
 * The PatientShell (left sidebar + top header) frames every *authenticated*
 * portal page. Login and registration are intentional exceptions — they
 * render without chrome so newcomers see a focused, full-screen auth flow
 * instead of an empty sidebar full of routes they can't reach yet.
 */
const SHELL_LESS_PATHS = new Set<string>([
  "/portal/login", "/portal/register", "/portal/forgot-password",
]);

export default function PortalLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (SHELL_LESS_PATHS.has(pathname)) {
    return <>{children}</>;
  }
  return <PatientShell>{children}</PatientShell>;
}
