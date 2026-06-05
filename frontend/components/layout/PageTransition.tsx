"use client";

/**
 * PageTransition — the standard page entrance animation for every portal.
 *
 * Mirrors the patient portal's content reveal
 * (`animate-in fade-in slide-in-from-bottom-3 duration-500`, via
 * `tailwindcss-animate`). Wrap a portal shell's `<main>` children with this
 * so every page fades + rises in on navigation — see
 * `docs/portal-design-system.md` §8.
 *
 * `key={pathname}` re-mounts the wrapper on every route change so the
 * animation replays as the user moves between pages (not just on first
 * load). `motion-reduce:animate-none` respects the OS "reduce motion"
 * setting.
 */

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

export function PageTransition({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  const pathname = usePathname();
  return (
    <div
      key={pathname}
      className={cn(
        "animate-in fade-in slide-in-from-bottom-3 duration-500 motion-reduce:animate-none",
        className,
      )}
    >
      {children}
    </div>
  );
}
