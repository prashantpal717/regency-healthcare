"use client";

/**
 * AriaBubble — single chat message bubble.
 *
 * Three role variants:
 *   - "user"   : right-aligned, cyan→violet brand gradient, white text.
 *   - "aria"   : left-aligned, glass-frosted card with AriaIcon avatar.
 *   - "system" : centred, italic, muted — connection errors etc.
 *
 * Sizing tuned for the 360×540 panel: 12px text, 8px paddings, 24px
 * avatar. Five+ bubbles fit on screen without scrolling.
 */

import { Phone, Volume2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/hooks/useI18n";
import { AriaIcon } from "./AriaIcon";
import type { AriaMessage } from "./useAriaChat";
import { cn } from "@/lib/utils";

interface AriaBubbleProps {
  message: AriaMessage;
  onReplayAudio?: (base64: string) => void;
  isLastAria?: boolean;
}

/** Render light Markdown (bullets + bold + newlines). */
function renderMarkdownLite(text: string): React.ReactNode {
  return text.split(/\n{2,}/).map((para, pi) => {
    const lines = para.split("\n");
    const allBullets = lines.every((l) => /^[\-•*]\s+/.test(l.trim()));
    if (allBullets) {
      return (
        <ul key={pi} className="list-disc pl-4 space-y-0.5">
          {lines.map((l, li) => (
            <li key={li}>{renderInline(l.replace(/^[\-•*]\s+/, ""))}</li>
          ))}
        </ul>
      );
    }
    return (
      <p key={pi} className={cn(pi > 0 && "mt-1.5")}>
        {lines.map((l, li) => (
          <span key={li}>
            {li > 0 && <br />}
            {renderInline(l)}
          </span>
        ))}
      </p>
    );
  });
}

/** Bold (`**text**`) inline renderer. */
function renderInline(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, i) =>
    p.startsWith("**") && p.endsWith("**") ? (
      <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong>
    ) : (
      <span key={i}>{p}</span>
    ),
  );
}

export function AriaBubble({ message, onReplayAudio, isLastAria }: AriaBubbleProps) {
  const { t } = useI18n();
  const isUser = message.role === "user";
  const isSystem = message.role === "system";

  if (isSystem) {
    return (
      <div className="my-1.5 px-3 text-center text-[11px] italic text-muted-foreground">
        {message.content}
      </div>
    );
  }

  return (
    <div
      className={cn(
        "flex gap-1.5 items-end my-1 px-2",
        isUser ? "justify-end" : "justify-start",
        "animate-in fade-in slide-in-from-bottom-1 duration-300",
      )}
    >
      {!isUser && (
        <div className="shrink-0 mb-0.5">
          <AriaIcon state="idle" size="xs" static={!isLastAria} />
        </div>
      )}

      <div className={cn("max-w-[88%] flex flex-col gap-0.5 min-w-0", isUser && "items-end")}>
        <div
          className={cn(
            "rounded-2xl px-2.5 py-1.5 text-[11.5px] leading-snug shadow-sm break-words",
            isUser
              ? "bg-gradient-to-br from-cyan-500 to-violet-600 text-white rounded-br-md shadow-cyan-500/20"
              // Phase 4 — dropped `backdrop-blur-md`: at 90% opacity it was
              // an invisible second glass layer stacked on the panel's own
              // blur. Bumped to 95% so the bubble still reads as content
              // sitting slightly forward of the panel, not a separate pane.
              : "bg-white/95 dark:bg-slate-800/95 border border-cyan-200/40 dark:border-cyan-800/40 text-foreground rounded-bl-md",
          )}
        >
          {renderMarkdownLite(message.content)}
        </div>

        {/* Aria-only affordances: TTS replay + handoff CTA */}
        {!isUser && (message.audioBase64 || message.requiresHandoff) && (
          <div className="flex gap-1.5 items-center pl-1">
            {message.audioBase64 && onReplayAudio && (
              <button
                type="button"
                onClick={() => onReplayAudio(message.audioBase64!)}
                aria-label={t.aria.replayAudio}
                className="inline-flex items-center gap-0.5 text-[10px] text-cyan-700 hover:text-cyan-900 dark:text-cyan-300"
              >
                <Volume2 className="h-2.5 w-2.5" aria-hidden />
                {t.aria.replayAudio}
              </button>
            )}
            {message.requiresHandoff && (
              <Button
                asChild
                size="sm"
                variant="outline"
                className="h-5 gap-0.5 text-[10px] border-cyan-400/60 text-cyan-700 hover:bg-cyan-50 px-1.5 py-0"
              >
                <a href="tel:+919228052805" aria-label={t.aria.callUs}>
                  <Phone className="h-2.5 w-2.5" aria-hidden />
                  {t.aria.callUs}
                </a>
              </Button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
