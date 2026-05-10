"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, useEffect, useRef } from "react";
import { Toaster } from "@/components/ui/toaster";

// ── MSW initialisation (dev-only, browser-only) ───────────────────────────────
// We dynamically import to ensure MSW code is never bundled for production
// or shipped to the server. The ref prevents double-init in React StrictMode.
async function startMSW() {
  const { initMocks } = await import("@/mocks/init");
  await initMocks();
}

const isMSWEnabled =
  typeof window !== "undefined" &&
  process.env.NODE_ENV === "development" &&
  process.env.NEXT_PUBLIC_USE_MSW === "true";

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: 1,
          },
        },
      })
  );

  // Track whether MSW is ready so we don't render children before the worker
  // is registered — otherwise the very first fetch might bypass the mock.
  const [mswReady, setMswReady] = useState(!isMSWEnabled);
  const mswStarted = useRef(false);

  useEffect(() => {
    if (!isMSWEnabled || mswStarted.current) return;
    mswStarted.current = true;
    startMSW()
      .then(() => setMswReady(true))
      .catch((err) => {
        // Don't hang the UI if MSW fails to register — render anyway and let
        // requests fall through (rewrites will hit the real backend).
        console.error("[MSW] Failed to start — falling back to live API.", err);
        setMswReady(true);
      });
  }, []);

  if (!mswReady) {
    // Brief flash while the service worker registers (~50 ms on first load)
    return null;
  }

  return (
    <QueryClientProvider client={queryClient}>
      {children}
      <Toaster />
    </QueryClientProvider>
  );
}
