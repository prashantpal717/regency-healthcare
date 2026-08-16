// ESLint flat config (ESLint 9+).
//
// Next.js 16 removed the `next lint` command and `next build` no longer runs
// ESLint, so linting is driven by the ESLint CLI directly (`npm run lint`).
// `eslint-config-next/core-web-vitals` is already a flat-config array and
// bundles the `next`, `next/typescript` and `next/core-web-vitals` rule sets
// plus ignores for `.next/**`, `out/**`, `build/**` and `next-env.d.ts`.
import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

export default [
  ...nextCoreWebVitals,
  {
    rules: {
      // Portals link across route groups with plain <a> in a few shells.
      "@next/next/no-html-link-for-pages": "off",

      // These React Compiler rules arrived with eslint-plugin-react-hooks v6
      // (pulled in by eslint-config-next 16) and flag ~49 pre-existing call
      // sites. Demoted to warnings so the Next 16 upgrade is lint-neutral —
      // they are style/correctness advice, and `next build` no longer lints.
      // TODO(prashant): work through these and restore them to "error".
      "react-hooks/set-state-in-effect": "warn",
      "react-hooks/immutability": "warn",
    },
  },
];
