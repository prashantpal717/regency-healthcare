"use client";

/**
 * useAriaChat — single source of truth for the Aria chat panel state.
 *
 * Responsibilities
 * ----------------
 * 1. Maintain the message transcript for the current session.
 * 2. Generate a stable per-session UUID stored in **sessionStorage** only
 *    (never localStorage) so the data does not persist across tabs / days
 *    — keeps the DPDP "session-only" promise structural.
 * 3. POST `/api/aria/chat` via TanStack Query mutation; trim history to
 *    the last 4 turns before sending to stay inside the token budget.
 * 4. Surface `consentGiven`, `language`, and `requiresHandoff` so the
 *    consent dialog, language selector and "Call Us" CTA can read state
 *    without prop-drilling.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ariaApi, type AriaChatResponse } from "@/lib/api";

export interface AriaMessage {
  id: string;
  role: "user" | "aria" | "system";
  content: string;
  intent?: string;
  audioBase64?: string;
  requiresHandoff?: boolean;
  timestamp: number;
}

const SESSION_KEY = "aria_session_id";
const CONSENT_KEY = "aria_consent";
const LANG_KEY = "aria_lang";
// Persisted across the session — when "1", the chat header speaker icon
// shows the muted state and Aria sends `voice_response: false` so the
// backend doesn't waste tokens generating TTS audio the user won't hear.
const MUTED_KEY = "aria_voice_muted";

function loadOrCreateSessionId(): string {
  if (typeof window === "undefined") return "ssr-placeholder";
  const existing = window.sessionStorage.getItem(SESSION_KEY);
  if (existing) return existing;
  const fresh = (crypto.randomUUID?.() ?? `aria-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  window.sessionStorage.setItem(SESSION_KEY, fresh);
  return fresh;
}

export interface UseAriaChatReturn {
  messages: AriaMessage[];
  isLoading: boolean;
  language: string;
  consentGiven: boolean;
  requiresHandoff: boolean;
  /**
   * Voice playback master switch. When `true`, Aria's replies are *not*
   * spoken aloud — the chat still works in text-only mode. Toggled by the
   * speaker icon in the chat header; persisted in sessionStorage.
   */
  voiceMuted: boolean;
  /** Toggle the persisted voice-mute preference. */
  toggleVoiceMuted: () => void;
  /**
   * Send a chat turn. `opts.voice` forces audio on/off for this turn;
   * if omitted, follows the global `voiceMuted` preference (default ON).
   */
  sendMessage: (text: string, opts?: { voice?: boolean }) => Promise<AriaChatResponse | null>;
  setLanguage: (lang: string) => void;
  grantConsent: () => void;
  declineConsent: () => void;
  resetConsent: () => void;
  clearChat: () => void;
  sessionId: string;
  pushGreeting: (text: string) => void;
  pushAriaMessage: (text: string, opts?: { requiresHandoff?: boolean }) => void;
}

export function useAriaChat(): UseAriaChatReturn {
  const [sessionId, setSessionId] = useState<string>("ssr-placeholder");
  const [messages, setMessages] = useState<AriaMessage[]>([]);
  const [language, setLanguageState] = useState<string>("en");
  const [consentGiven, setConsentGiven] = useState<boolean>(false);
  const [requiresHandoff, setRequiresHandoff] = useState<boolean>(false);
  // Default voice ON — Aria speaks every reply unless the user mutes via
  // the speaker icon in the header. Hydrated from sessionStorage below.
  const [voiceMuted, setVoiceMuted] = useState<boolean>(false);

  // ── Hydrate from sessionStorage once on mount (client-only). ─────────────
  useEffect(() => {
    setSessionId(loadOrCreateSessionId());
    const storedLang = window.sessionStorage.getItem(LANG_KEY);
    if (storedLang) setLanguageState(storedLang);
    const storedConsent = window.sessionStorage.getItem(CONSENT_KEY);
    if (storedConsent === "1") setConsentGiven(true);
    const storedMuted = window.sessionStorage.getItem(MUTED_KEY);
    if (storedMuted === "1") setVoiceMuted(true);
  }, []);

  const toggleVoiceMuted = useCallback(() => {
    setVoiceMuted((prev) => {
      const next = !prev;
      if (typeof window !== "undefined") {
        window.sessionStorage.setItem(MUTED_KEY, next ? "1" : "0");
      }
      return next;
    });
  }, []);

  const setLanguage = useCallback((lang: string) => {
    setLanguageState(lang);
    if (typeof window !== "undefined") window.sessionStorage.setItem(LANG_KEY, lang);
  }, []);

  const grantConsent = useCallback(() => {
    setConsentGiven(true);
    if (typeof window !== "undefined") window.sessionStorage.setItem(CONSENT_KEY, "1");
  }, []);

  const declineConsent = useCallback(() => {
    setConsentGiven(false);
    if (typeof window !== "undefined") window.sessionStorage.removeItem(CONSENT_KEY);
  }, []);

  const resetConsent = useCallback(() => {
    setConsentGiven(false);
    if (typeof window !== "undefined") window.sessionStorage.removeItem(CONSENT_KEY);
  }, []);

  const mutation = useMutation({
    mutationFn: ariaApi.chat,
  });

  /** First-message greeting — only inserts when the transcript is empty
   *  so re-opening the panel doesn't pile up duplicates. */
  const pushGreeting = useCallback((text: string) => {
    setMessages((prev) =>
      prev.length === 0
        ? [{
            id: crypto.randomUUID(),
            role: "aria",
            content: text,
            timestamp: Date.now(),
          }]
        : prev,
    );
  }, []);

  /** Synthetic Aria message — always appended. Used to surface booking
   *  confirmations and other system-generated outcomes inside the chat. */
  const pushAriaMessage = useCallback((text: string, opts?: { requiresHandoff?: boolean }) => {
    setMessages((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        role: "aria",
        content: text,
        requiresHandoff: opts?.requiresHandoff,
        timestamp: Date.now(),
      },
    ]);
  }, []);

  const sendMessage = useCallback<UseAriaChatReturn["sendMessage"]>(
    async (text, opts) => {
      const trimmed = text.trim();
      if (!trimmed) return null;

      const userMsg: AriaMessage = {
        id: crypto.randomUUID(),
        role: "user",
        content: trimmed,
        timestamp: Date.now(),
      };
      // Snapshot existing transcript BEFORE we append the user message so
      // the history sent to the server matches what the LLM has already
      // seen — appending the new message twice would inflate the prompt.
      const history: { role: "user" | "assistant" | "system"; content: string }[] = messages
        .slice(-8)
        .map((m) => ({
          role: (m.role === "aria" ? "assistant" : m.role) as "user" | "assistant" | "system",
          content: m.content,
        }));

      setMessages((prev) => [...prev, userMsg]);

      // Default voice ON unless caller opted out OR the user has muted via
      // the speaker icon. `opts.voice` (when explicitly provided) always wins
      // — e.g. mic-driven turns can force audio even when muted, callers can
      // suppress audio on a per-message basis.
      const wantsVoice =
        opts?.voice !== undefined ? Boolean(opts.voice) : !voiceMuted;

      try {
        const res = await mutation.mutateAsync({
          message: trimmed,
          session_id: sessionId,
          language,
          voice_response: wantsVoice,
          consent_given: consentGiven,
          conversation_history: history,
        });

        const ariaMsg: AriaMessage = {
          id: crypto.randomUUID(),
          role: "aria",
          content: res.response,
          intent: res.intent,
          audioBase64: res.audio_base64 || undefined,
          requiresHandoff: res.requires_handoff,
          timestamp: Date.now(),
        };
        setMessages((prev) => [...prev, ariaMsg]);
        // Sync detected language back if server overrode the client hint.
        if (res.language && res.language !== language) setLanguage(res.language);
        setRequiresHandoff(Boolean(res.requires_handoff));
        return res;
      } catch (err) {
        const errMsg: AriaMessage = {
          id: crypto.randomUUID(),
          role: "system",
          content:
            language === "hi"
              ? "क्षमा करें, मुझे कनेक्ट करने में समस्या आ रही है। कृपया 92 2805 2805 पर कॉल करें।"
              : "Sorry, I'm having trouble connecting. Please call 92 2805 2805.",
          requiresHandoff: true,
          timestamp: Date.now(),
        };
        setMessages((prev) => [...prev, errMsg]);
        setRequiresHandoff(true);
        return null;
      }
    },
    [messages, mutation, sessionId, language, consentGiven, voiceMuted, setLanguage],
  );

  const clearChat = useCallback(() => {
    setMessages([]);
    setRequiresHandoff(false);
  }, []);

  return useMemo(
    () => ({
      messages,
      isLoading: mutation.isPending,
      language,
      consentGiven,
      requiresHandoff,
      voiceMuted,
      toggleVoiceMuted,
      sendMessage,
      setLanguage,
      grantConsent,
      declineConsent,
      resetConsent,
      clearChat,
      sessionId,
      pushGreeting,
      pushAriaMessage,
    }),
    [
      messages, mutation.isPending, language, consentGiven, requiresHandoff,
      voiceMuted, toggleVoiceMuted,
      sendMessage, setLanguage, grantConsent, declineConsent, resetConsent,
      clearChat, sessionId, pushGreeting, pushAriaMessage,
    ],
  );
}
