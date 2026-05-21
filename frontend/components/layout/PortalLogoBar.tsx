"use client";

import Link from "next/link";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";

export function PortalLogoBar() {
  const { t } = useI18n();

  return (
    <header className="sticky top-0 z-40 w-full border-b bg-background/95 backdrop-blur print:hidden">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center">
        <Link
          href="/home"
          className="group flex items-center gap-2 shrink-0"
          aria-label={t.common.appName}
        >
          <LogoMark size="sm" />
          <LogoText size="md" className="hidden sm:flex" />
          <span className="sm:hidden text-sm font-bold tracking-tight">
            <span className="bg-clip-text text-transparent bg-gradient-to-br from-slate-700 to-blue-600 dark:from-slate-200 dark:to-cyan-400">
              RH
            </span>
          </span>
        </Link>
      </div>
    </header>
  );
}
