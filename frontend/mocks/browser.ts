/**
 * MSW browser worker instance.
 *
 * Registers all handlers from `./handlers` with the browser service
 * worker. Started at app boot by `mocks/init.ts`.
 *
 * Prerequisite: `npx msw init public/` must be run once to copy the
 * `mockServiceWorker.js` file into the Next.js public directory.
 */

import { setupWorker } from "msw/browser";
import { handlers } from "./handlers";

// Browser-side MSW service worker.
// `npx msw init public/` must be run once to copy mockServiceWorker.js into public/.
export const worker = setupWorker(...handlers);
