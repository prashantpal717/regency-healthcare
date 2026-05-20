"use client";

import Link from "next/link";
import { LogoMark } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";

export function PortalLogoBar() {
  const { t } = useI18n();

  return (
    <header className="sticky top-0 z-40 w-full border-b bg-background/95 backdrop-blur print:hidden">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center">
        <Link
          href="/home"
          className="flex items-center gap-2 shrink-0"
          aria-label={t.common.appName}
        >
          <LogoMark size="sm" />
          <div className="hidden sm:flex flex-col leading-none">
            <span className="text-sm font-bold tracking-tight">
              <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
              <span className="text-blue-600">HEALTH</span>
            </span>
            <span className="text-[7px] font-semibold tracking-[0.12em] text-muted-foreground">
              BHAROSE KA SPECIALIST
            </span>
          </div>
          <span className="sm:hidden text-sm font-bold text-foreground">RH</span>
        </Link>
      </div>
    </header>
  );
}
