"use client";

import { Bot, X, Minimize2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { AriaChat } from "./AriaChat";
import { cn } from "@/lib/utils";

export function AriaWidget() {
  const { t } = useI18n();
  const isOpen = useAppStore((s) => s.isAriaOpen);
  const setOpen = useAppStore((s) => s.setAriaOpen);

  return (
    <>
      {/* Floating panel */}
      <div
        className={cn(
          "fixed bottom-20 right-4 z-50 w-[360px] max-w-[calc(100vw-2rem)] rounded-2xl border bg-background shadow-2xl flex flex-col transition-all duration-300",
          isOpen
            ? "opacity-100 translate-y-0 pointer-events-auto h-[520px]"
            : "opacity-0 translate-y-4 pointer-events-none h-[520px]"
        )}
        aria-hidden={!isOpen}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b rounded-t-2xl bg-primary text-primary-foreground">
          <div className="flex items-center gap-2">
            <div className="h-7 w-7 rounded-full bg-white/20 flex items-center justify-center">
              <Bot className="h-4 w-4" aria-hidden />
            </div>
            <div>
              <p className="font-semibold text-sm leading-none">{t.aria.title}</p>
              <p className="text-xs text-primary-foreground/70">{t.aria.subtitle}</p>
            </div>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7 text-primary-foreground/70 hover:text-primary-foreground hover:bg-white/20"
            onClick={() => setOpen(false)}
            aria-label={t.common.close}
          >
            <X className="h-4 w-4" aria-hidden />
          </Button>
        </div>

        {/* Chat body */}
        <div className="flex-1 min-h-0">
          {isOpen && <AriaChat />}
        </div>
      </div>

      {/* FAB */}
      <Button
        onClick={() => setOpen(!isOpen)}
        className={cn(
          "fixed bottom-4 right-4 z-50 h-14 w-14 rounded-full shadow-lg transition-transform duration-200",
          isOpen && "scale-90"
        )}
        size="icon"
        aria-label={isOpen ? t.common.close : t.aria.subtitle}
        aria-expanded={isOpen}
      >
        {isOpen ? (
          <Minimize2 className="h-6 w-6" aria-hidden />
        ) : (
          <Bot className="h-6 w-6" aria-hidden />
        )}
      </Button>
    </>
  );
}
