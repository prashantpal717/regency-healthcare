---
description: Update documentation after a feature lands — routes updates to the right scoped files
argument-hint: <feature-name-or-short-description>
---

# /doc-feature

After a feature lands, this command surveys the change and writes the
update to the **right scoped file** instead of the root monolith.

## Argument
- `$1` (feature name / short description) — what to look up + where it landed

## Workflow

1. **Survey the change** (read-only first):
   - `git diff --stat` — file footprint
   - `git log -1 --name-only` — files in the last commit
   - Identify subsystems touched (`backend/` / `frontend/` / both / `docs/`)
   - Identify route groups touched (`(public)` / `(portal)` / `(doctor)` / `(admin)`)
   - Note new endpoints, new models, new env vars, new pages

2. **Route the updates to the right docs:**

   | Change | Update |
   |---|---|
   | New backend endpoint | `backend/ARCHITECTURE.md §4` router table + `CODE_DOCUMENTATION_REPORT.md §2.x` |
   | New service | `backend/ARCHITECTURE.md §5` services table |
   | New model / column / migration | `backend/ARCHITECTURE.md §6` migration list + `CODE_DOCUMENTATION_REPORT.md §3.x` data-model table |
   | New env var | `backend/app/config.py` docstring + `.env.example` + `CODE_DOCUMENTATION_REPORT.md §4.1` |
   | New frontend page | The portal's scoped `CLAUDE.md` page-inventory + `frontend/ARCHITECTURE.md` (§8/9/10/11 by portal) |
   | New shared component | `frontend/ARCHITECTURE.md §6` |
   | New `xxxApi` block | `frontend/ARCHITECTURE.md §4` |
   | New i18n namespace | Mention in scoped `CLAUDE.md`; verify parity in `en.ts` + `hi.ts` |
   | New background job | `backend/ARCHITECTURE.md §8` |
   | New compliance rule | Root `CLAUDE.md` hard rules + the relevant scoped `CLAUDE.md` |
   | New portal | Root `CLAUDE.md` portal inventory + `CODE_DOCUMENTATION_REPORT.md §1` features-delivered + §8 changelog |
   | Anything user-visible | `CODE_DOCUMENTATION_REPORT.md §1 features-delivered` |

3. **Always update `CODE_DOCUMENTATION_REPORT.md §8 Delivery Summary`** with a one-line entry under the right milestone (or create a new milestone if it's a substantial body of work).

4. **Never update root `Architecture.md`** unless cross-cutting plumbing genuinely changed. That file is a 1-page index — keep it pristine.

5. **Verify after writing:**
   - Every claim is traceable to a file in the repo
   - No duplicate content (one source of truth per topic)
   - All file paths cited actually exist
   - Headers stay numbered sequentially in `<subsystem>/ARCHITECTURE.md`

## Anti-patterns

- ❌ Dumping everything into `CODE_DOCUMENTATION_REPORT.md`
- ❌ Updating root `Architecture.md` for a feature-level change
- ❌ Adding the same content to multiple files (use cross-links)
- ❌ Writing positive rules in `CLAUDE.md` when an anti-pattern would be more useful

## Output

Print a summary table:

| File | Lines added | Section updated |
|---|---|---|
| `…/scoped/CLAUDE.md` | +12 | "Page inventory" |
| `…/ARCHITECTURE.md` | +5 | §4 router table |
| `CODE_DOCUMENTATION_REPORT.md` | +8 | §1.x + §8 changelog |

Total files touched: N.
