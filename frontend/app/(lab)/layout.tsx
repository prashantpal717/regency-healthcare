import type { ReactNode } from "react";

/**
 * Lab & Pathology portal root layout (L1-D).
 *
 * The chrome (AdminGuard + sidebar + header) lives in
 * `app/(lab)/lab/layout.tsx` so this root stays a thin pass-through,
 * mirroring the front-desk route group.
 */
export default function LabRootLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
