import type { ReactNode } from "react";

/**
 * Employee Self-Service (ESS) portal layout root (HR programme S0).
 *
 * The actual chrome (EmployeeGuard + sidebar + header) lives in
 * `app/(employee)/employee/layout.tsx` so pages outside the /employee/*
 * tree can share this root without inheriting the shell — mirrors the
 * Front Desk route-group convention.
 */
export default function EmployeeRootLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
