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
   - Identify route groups touched (`(public)` / `(portal)` / `(doctor)` /
     `(admin)` incl. `hr`/`inventory` sub-portals / `(frontdesk)` / `(lab)` /
     `(blood-bank)` / `(employee)` / `(command-centre)` / `voice/` sidecar)
   - Note new endpoints, new models, new env vars, new pages

2. **Route the updates to the right docs:**

    | Change | Update |
    |---|---|
    | New backend endpoint | `backend/ARCHITECTURE.md §4` router table + `docs/api_reference.md` |
    | New service | `backend/ARCHITECTURE.md §5` services table |
    | New model / column / migration | `backend/ARCHITECTURE.md §6` migration list + `docs/database_schema.md` |
    | New env var | `backend/app/config.py` docstring + `.env.example` + `docs/config_and_env.md` |
    | New frontend page | The portal's scoped `CLAUDE.md` page-inventory + `frontend/ARCHITECTURE.md` (§8/9/10/11 by portal) |
    | New shared component | `frontend/ARCHITECTURE.md §6` |
    | New `xxxApi` block | `frontend/ARCHITECTURE.md §4` |
    | New i18n namespace | Mention in scoped `CLAUDE.md`; verify parity in `en.ts` + `hi.ts` |
    | New background job | `backend/ARCHITECTURE.md §8` |
    | New compliance rule | Root `CLAUDE.md` hard rules + `docs/compliance.md` + the relevant scoped `CLAUDE.md` |
    | New portal | `docs/portals.md` + `docs/features_delivered.md` + `docs/changelog.md` |
    | Anything user-visible | `docs/features_delivered.md` |

3. **Always update `docs/changelog.md`** with a one-line entry under the right milestone (or create a new milestone if it's a substantial body of work).

4. **Never update root `ARCHITECTURE.md`** unless cross-cutting plumbing genuinely changed. That file is a 1-page index — keep it pristine.

5. **Verify after writing:**
   - Every claim is traceable to a file in the repo
   - No duplicate content (one source of truth per topic)
   - All file paths cited actually exist
   - Headers stay numbered sequentially in `<subsystem>/ARCHITECTURE.md`

## Anti-patterns

- ❌ Proactively updating docs on simple dev turns. Only update docs when explicitly requested or at milestone end.
- ❌ Updating root `ARCHITECTURE.md` for a feature-level change
- ❌ Adding the same content to multiple files (use cross-links)
- ❌ Writing positive rules in `CLAUDE.md` when an anti-pattern would be more useful

## Output

Print a summary table:

| File | Lines added | Section updated |
|---|---|---|
| `…/scoped/CLAUDE.md` | +12 | "Page inventory" |
| `…/ARCHITECTURE.md` | +5 | §4 router table |
| `docs/features_delivered.md` | +8 | §1.x |
| `docs/changelog.md` | +2 | Milestone changelog |

Total files touched: N.
