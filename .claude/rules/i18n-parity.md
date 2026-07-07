---
paths:
  - "frontend/**/*.{ts,tsx}"
---

<!-- Owner: prashant · Added 2026-07-07 (ADR 0008). Compact restatement of the
     root hard rule so it's in context during any frontend edit. -->

# i18n parity (en + hi)

Every user-facing string ships in **both** `frontend/lib/i18n/en.ts` and
`frontend/lib/i18n/hi.ts` — key structures must stay identical (parity is
TS-enforced).

Namespace by portal: `t.portal.*` (patient) · `t.doctor.*` · `t.lab.*` ·
`t.bloodBank.*` · `t.employee.*` · `t.inventory.*` · `t.frontDesk.*` ·
`t.commandCentre.*` · public site uses `t.*` dictionary selectors.

Adding a string to `en.ts` without its `hi.ts` counterpart breaks the build —
add both in the same edit.
