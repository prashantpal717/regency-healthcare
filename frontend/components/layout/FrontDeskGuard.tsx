"use client";

/**
 * Front Desk Portal route guard (M19.10).
 *
 * Renders children only for `front_desk` or `admin` roles.
 * All other roles (including patients) are redirected to /staff-login
 * with the portal context set to "frontdesk" so the login page shows
 * the right branding.
 */

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAppStore } from "@/lib/store";

const ALLOWED = ["front_desk", "admin"];

interface FrontDeskGuardProps {
  children: React.ReactNode;
}

export function FrontDeskGuard({ children }: FrontDeskGuardProps) {
  const router = useRouter();
  const pathname = usePathname();
  const role = useAppStore((s) => s.role);
  const token = useAppStore((s) => s.token);

  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);

  const isAllowed = !!token && !!role && ALLOWED.includes(role);

  useEffect(() => {
    if (!hydrated || isAllowed) return;
    const next = encodeURIComponent(pathname || "/frontdesk");
    const reason = token ? "expired" : "auth";
    router.replace(`/staff-login?next=${next}&reason=${reason}&portal=frontdesk`);
  }, [hydrated, isAllowed, token, pathname, router]);

  if (!hydrated || !isAllowed) return null;
  return <>{children}</>;
}
