/**
 * Top-level client-side provider tree.
 *
 * Wraps the entire app (mounted from `app/layout.tsx`) with:
 *  - `QueryClientProvider` — single React Query client for the session.
 *  - `Toaster`             — global toast notification surface.
 *  - MSW worker bootstrap  — dev-only, gated by `NEXT_PUBLIC_USE_MSW`.
 *
 * MSW gating
 * ----------
 * Mock Service Worker code must never reach production bundles. We use a
 * dynamic `import("@/mocks/init")` so webpack tree-shakes it out of any
 * non-dev build, and we only attempt to start it when:
 *   1. We're in the browser (`typeof window !== "undefined"`),
 *   2. `NODE_ENV === "development"`,
 *   3. `NEXT_PUBLIC_USE_MSW === "true"`.
 *
 * If startup fails (e.g. the service worker file is missing), we log the
 * error and let the app render anyway so requests fall through to the real
 * backend via the Next.js rewrite rules.
 *
 * StrictMode safety
 * -----------------
 * React Strict Mode mounts effects twice in dev. The `mswStarted` ref
 * guards against double-registration of the service worker.
 */

"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, useEffect, useRef } from "react";
import { Toaster } from "@/components/ui/toaster";

/**
 * Lazy-load and start the MSW browser worker. Returns once `worker.start()`
 * resolves; the await is important — the very first fetch could otherwise
 * race past the registration and bypass the mock.
 */
async function startMSW() {
  const { initMocks } = await import("@/mocks/init");
  await initMocks();
}

/** Resolved once at module evaluation time — cheap, no need to memoise. */
const isMSWEnabled =
  typeof window !== "undefined" &&
  process.env.NODE_ENV === "development" &&
  process.env.NEXT_PUBLIC_USE_MSW === "true";

/**
 * Single client-side provider component.
 *
 * Renders `null` for one paint while MSW registers (when enabled) so the
 * very first network request always hits the mock worker. The `mswReady`
 * gate is bypassed entirely when MSW isn't enabled — production renders
 * children immediately.
 */
export function Providers({ children }: { children: React.ReactNode }) {
  // One QueryClient for the lifetime of the page. `useState` with an
  // initialiser ensures we don't recreate it on every render.
  //
  // Defaults chosen specifically to make portal page-to-page navigation
  // feel instant:
  //   • staleTime: 30s
  //       — repeated visits within 30s reuse the cached payload with no
  //         network call, eliminating the spinner-on-back-button feel.
  //   • gcTime: 10 min
  //       — keeps data in the cache for 10 minutes after a component
  //         unmounts, so navigating away and coming back is free.
  //   • refetchOnMount: false
  //       — React Query's default ("always") forces a refetch every time
  //         a query mounts, which means each portal navigation re-hits the
  //         API even when the cached data is still fresh. Setting this to
  //         false honours `staleTime` properly. Critical lists that need
  //         to feel live (dashboard, notifications) continue to opt-in
  //         via their own `refetchInterval`.
  //   • refetchOnWindowFocus: false
  //       — alt-tabbing back to the tab used to trigger a wave of
  //         refetches that locked up the UI; let the periodic
  //         `refetchInterval` handle freshness instead.
  //   • retry: 1
  //       — one cheap retry on transient network blips.
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime:           30_000,
            gcTime:              10 * 60_000,
            refetchOnMount:      false,
            refetchOnWindowFocus: false,
            refetchOnReconnect:  true,
            retry:               1,
          },
        },
      })
  );

  // When MSW is disabled we're "ready" immediately. When enabled we wait
  // for the worker to register before rendering children, otherwise the
  // first fetch in a child component might race the registration.
  const [mswReady, setMswReady] = useState(!isMSWEnabled);
  const mswStarted = useRef(false);

  useEffect(() => {
    if (!isMSWEnabled || mswStarted.current) return;
    mswStarted.current = true;
    startMSW()
      .then(() => setMswReady(true))
      .catch((err) => {
        // Don't hang the UI on MSW failure — render anyway and let
        // requests fall through to the real backend via Next.js rewrites.
        console.error("[MSW] Failed to start — falling back to live API.", err);
        setMswReady(true);
      });
  }, []);

  if (!mswReady) {
    // ~50 ms blank flash on first dev load while the service worker
    // registers. Acceptable trade-off for guaranteed first-fetch interception.
    return null;
  }

  return (
    <QueryClientProvider client={queryClient}>
      {children}
      <Toaster />
    </QueryClientProvider>
  );
}
