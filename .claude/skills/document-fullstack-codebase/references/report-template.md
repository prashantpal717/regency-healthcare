# Documentation-Audit Report Template

<!-- Moved out of SKILL.md body 2026-07-07 (ADR 0008) so the template only
     loads when an audit run actually needs it. -->

Use for standalone documentation-audit runs (Step 6 of the skill). For
feature work, update the scoped docs per `architecture-update.md` instead —
and only when the user has requested documentation updates.

```md
# Code Documentation Report — Regency Healthcare

Generated: <date>

## 1. Executive Summary
<What was documented/changed and why.>

## 2. Areas Scanned
| Area | Path | Role | Status |
|------|------|------|--------|
| Frontend | `<path>` | `<role>` | Updated / Reviewed / Skipped |
| Backend  | `<path>` | `<role>` | Updated / Reviewed / Skipped |

## 3. Frontend Changes
### Components
- `<file>` — <what was added>

### Hooks & State
- `<file>` — <what was added>

### API, Streaming & Auth
- `<file>` — <what was added>

## 4. Backend Changes
### Routers
- `<file>` — <what was added>

### Services
- `<file>` — <what was added>

### Models & Schemas
- `<file>` — <what was added>

### AI / Auth / Cache / Jobs
- `<file>` — <what was added>

## 5. Files Updated
| File | Change | Notes |
|------|--------|-------|
| `<file>` | Comments / Docstrings / Module docs | <notes> |

## 6. Assumptions Captured
- <assumption>

## 7. Security Areas Documented
- JWT / OTP / role-gate
- Sensitive logging restrictions
- LLM HITL gate — no auto-save
- Patient data minimisation
- DPDP / IT Act consent capture

## 8. Scoped Docs Updated
- [ ] `backend/ARCHITECTURE.md` — sections updated: <list>
- [ ] `frontend/ARCHITECTURE.md` — sections updated: <list>
- [ ] `docs/features_delivered.md` — feature entry added / updated
- [ ] Root `ARCHITECTURE.md` — only if cross-cutting plumbing changed

## 9. Follow-Up Recommendations
- <recommendation>

## 10. Verification Checklist
- [ ] No business logic changed
- [ ] No secrets in comments
- [ ] Comments explain intent (why, not what)
- [ ] All public APIs and endpoints have contract comments
- [ ] Auth + role checks documented
- [ ] LLM streaming and HITL behaviour documented
- [ ] i18n keys added in both en.ts and hi.ts
- [ ] Scoped architecture docs updated (required for new features)
- [ ] Report reflects actual files changed
```
