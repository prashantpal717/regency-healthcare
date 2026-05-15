/**
 * Aria — patient-facing AI health chatbot.
 *
 * Streams a conversational reply from `/api/aria/chat` and renders it as
 * a typing-style assistant message. Special events in the SSE stream:
 *
 *   - `token`     → append text to the current assistant bubble.
 *   - `triage`    → attach a `<TriageCard>` (severity + specialty +
 *                   doctor suggestions) underneath the bubble.
 *   - `emergency` → open the `<EmergencyModal>` overlay with the
 *                   hospital's emergency phone number.
 *   - `done`      → mark the bubble as complete (stop the cursor blink).
 *   - `error`     → replace the bubble's content with a localised
 *                   network-error string.
 *
 * The component is intentionally chatty about state:
 *   - `messages`      — the full transcript (user + assistant turns).
 *   - `isTyping`      — gates the input + disables the send button.
 *   - `showEmergency` — toggles the modal independently of the message
 *                       stream so the user sees the emergency notice
 *                       even if they scroll away.
 *
 * Cancellation is wired through an `AbortController` so a user starting
 * a new message aborts the previous stream cleanly (no orphaned tokens).
 */

"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { streamSSE } from "@/lib/utils/sse";
import { TriageCard, type TriageData } from "./TriageCard";
import { EmergencyModal } from "./EmergencyModal";
import { cn } from "@/lib/utils";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  triage?: TriageData;
  isStreaming?: boolean;
}

type SSEEvent =
  | { type: "token"; content: string }
  | { type: "triage"; severity: string; specialty: string; confidence: number; suggested_doctors: [] }
  | { type: "emergency" }
  | { type: "done" }
  | { type: "error"; message: string };

export function AriaChat() {
  const { t, lang } = useI18n();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isTyping, setIsTyping] = useState(false);
  const [showEmergency, setShowEmergency] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isTyping]);

  const sendMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || isTyping) return;

      const userMsg: Message = {
        id: crypto.randomUUID(),
        role: "user",
        content: trimmed,
      };
      const assistantId = crypto.randomUUID();
      const assistantMsg: Message = {
        id: assistantId,
        role: "assistant",
        content: "",
        isStreaming: true,
      };

      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setInput("");
      setIsTyping(true);

      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;

      try {
        await streamSSE<SSEEvent>(
          "/api/aria/chat",
          { message: trimmed, language: lang },
          (ev) => {
            if (ev.type === "token") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId
                    ? { ...m, content: m.content + ev.content }
                    : m
                )
              );
            } else if (ev.type === "triage") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId
                    ? {
                        ...m,
                        triage: {
                          severity: ev.severity as TriageData["severity"],
                          specialty: ev.specialty,
                          confidence: ev.confidence,
                          suggested_doctors: ev.suggested_doctors,
                        },
                      }
                    : m
                )
              );
            } else if (ev.type === "emergency") {
              setShowEmergency(true);
            } else if (ev.type === "done") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, isStreaming: false } : m
                )
              );
            }
          },
          ctrl.signal
        );

      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, content: t.errors.network, isStreaming: false }
                : m
            )
          );
        }
      } finally {
        setIsTyping(false);
        inputRef.current?.focus();
      }
    },
    [isTyping, lang, t.errors.network]
  );

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  return (
    <>
      {showEmergency && (
        <EmergencyModal onClose={() => setShowEmergency(false)} />
      )}

      <div className="flex flex-col h-full">
        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          {messages.length === 0 && (
            <div className="space-y-3">
              <p className="text-xs text-muted-foreground text-center">
                {t.aria.disclaimer}
              </p>
              <div className="flex flex-wrap gap-2">
                {t.aria.suggestions.map((s, i) => (
                  <button
                    key={i}
                    onClick={() => sendMessage(s)}
                    className="text-xs rounded-full border border-primary/40 bg-primary/5 hover:bg-primary/10 text-primary px-3 py-1.5 transition-colors"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={cn(
                "flex flex-col gap-1.5 max-w-[85%]",
                msg.role === "user" ? "ml-auto items-end" : "items-start"
              )}
            >
              <div
                className={cn(
                  "rounded-2xl px-3 py-2 text-sm leading-relaxed",
                  msg.role === "user"
                    ? "bg-primary text-primary-foreground rounded-br-sm"
                    : "bg-muted rounded-bl-sm"
                )}
              >
                {msg.content || (msg.isStreaming && (
                  <span className="typing-cursor" aria-label={t.aria.typing} />
                ))}
                {msg.isStreaming && msg.content && (
                  <span className="typing-cursor ml-0.5" aria-hidden />
                )}
              </div>
              {msg.triage && <TriageCard triage={msg.triage} />}
            </div>
          ))}

          {isTyping && messages[messages.length - 1]?.role === "user" && (
            <div className="flex items-start gap-2">
              <Skeleton className="h-8 w-24 rounded-2xl rounded-bl-sm" />
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* Disclaimer */}
        {messages.length > 0 && (
          <p className="px-4 text-[10px] text-muted-foreground text-center">
            {t.aria.disclaimer}
          </p>
        )}

        {/* Input */}
        <form
          onSubmit={handleSubmit}
          className="flex items-center gap-2 px-4 pb-4 pt-2 border-t"
        >
          <Input
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={t.aria.placeholder}
            disabled={isTyping}
            className="flex-1 text-sm"
            aria-label={t.aria.placeholder}
          />
          <Button
            type="submit"
            size="icon"
            disabled={!input.trim() || isTyping}
            aria-label={t.aria.send}
          >
            <Send className="h-4 w-4" aria-hidden />
          </Button>
        </form>
      </div>
    </>
  );
}
