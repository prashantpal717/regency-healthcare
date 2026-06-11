import type { ReactNode } from "react";

/**
 * Route-group boundary for the Blood Bank portal.
 *
 * Thin pass-through (no chrome) — the actual shell (guard + sidebar + header)
 * lives one level deeper in `blood-bank/layout.tsx`, mirroring the `(lab)`
 * group so URLs stay clean (`/blood-bank/*`).
 */
export default function BloodBankGroupLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
