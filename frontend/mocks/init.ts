/**
 * Called once in development to start the MSW browser worker.
 * Imported via dynamic `import()` inside a useEffect so it never runs on the server.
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
