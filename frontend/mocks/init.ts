/**
 * MSW worker bootstrap entry point.
 *
 * Called once from `Providers` via a dynamic import inside `useEffect`.
 * Starts the browser-side service worker with `onUnhandledRequest:
 * "bypass"` so Next.js internals (HMR, fonts, RSC) pass through
 * uninterrupted while all `/api/*` calls are intercepted.
 *
 * The service worker file (`public/mockServiceWorker.js`) is copied
 * from `node_modules/msw/lib/` — regenerate it after MSW upgrades.
 */
export async function initMocks(): Promise<void> {
  const { worker } = await import("./browser");
  await worker.start({
    // Pass through any request that isn't explicitly mocked
    // (e.g. Next.js internals, font loading, etc.)
    onUnhandledRequest: "bypass",
    serviceWorker: {
      url: "/mockServiceWorker.js",
    },
  });
  console.info("[MSW] Mock Service Worker started — all /api/* calls are intercepted.");
}
