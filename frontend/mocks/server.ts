import { setupServer } from "msw/node";
import { handlers } from "./handlers";

// Node-side MSW server used when Next.js renders on the server during dev
// (e.g. Server Components fetching /api/* directly — the rewrite target is
// missing because there's no FastAPI running).
export const server = setupServer(...handlers);
