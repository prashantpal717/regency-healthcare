import type { ReactNode } from "react";

/**
 * Front Desk portal layout root (M19.10).
 *
 * The actual chrome (FrontDeskGuard + sidebar + header) lives in
 * `app/(frontdesk)/frontdesk/layout.tsx` so pages outside the
 * /frontdesk/* tree can share this root without inheriting the shell.
 */
export default function FrontDeskRootLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
