import { setupWorker } from "msw/browser";
import { handlers } from "./handlers";

// Browser-side MSW service worker.
// `npx msw init public/` must be run once to copy mockServiceWorker.js into public/.
export const worker = setupWorker(...handlers);
