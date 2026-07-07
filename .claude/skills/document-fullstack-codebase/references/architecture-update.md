# Scoped Architecture Docs Update Guide — Regency Healthcare

Root `ARCHITECTURE.md` is a **1-page index — never add feature details there.**
All content routes to scoped docs:

| What changed | Target file |
|---|---|
| Backend routes, services, models, migrations, jobs, AI endpoints | `backend/ARCHITECTURE.md` |
| Frontend pages, components, portals, SSE, state patterns | `frontend/ARCHITECTURE.md` |
| Delivered feature state, API tables, data models, env vars, tests, TODOs | The modular `docs/` set — `features_delivered.md` · `api_reference.md` · `database_schema.md` · `config_and_env.md` · `testing_coverage.md` · `known_issues.md` (index: `docs/README.md`) |
| New portal added to inventory | `docs/portals.md` (SSOT) + `frontend/ARCHITECTURE.md` |
| New cross-cutting plumbing (auth model, global middleware, top-level invariant) | Root `ARCHITECTURE.md` + the relevant scoped doc |

---

## Routing by change type

### New backend route / router file
→ `backend/ARCHITECTURE.md` — routers table + directory layout.
→ `docs/features_delivered.md` + `docs/api_reference.md`.

### New frontend page / portal route
→ `frontend/ARCHITECTURE.md` — portal/page map + route group table.
→ `docs/features_delivered.md` — delivered features entry.

### New ORM model + Alembic migration
→ `backend/ARCHITECTURE.md` — data model section.
→ `docs/database_schema.md` — data models table.
Always commit migration file + model edit in the same PR.

### New React component (shared or domain)
→ `frontend/ARCHITECTURE.md` — component inventory for the owning portal.

### New AI endpoint — Anthropic HITL (doctor portal)
→ `backend/ARCHITECTURE.md` — AI endpoints table + SSE event shapes (if new event type).
→ `docs/features_delivered.md` — AI features section.
Document: input clinical context fields · SSE event types · HITL contract · fallback.

### New AI endpoint — OpenAI / LangChain / LangGraph (Aria, health insights)
→ `backend/ARCHITECTURE.md` — AI endpoints table + LangGraph graph/chain name.
→ `docs/features_delivered.md` — AI features section.
Document: graph/chain name · model · RAG source · state checkpoint contract · PII notes.

### New background job (APScheduler)
→ `backend/ARCHITECTURE.md` — background jobs section.
Document: schedule · idempotency · side effects · failure behaviour.

### New config key / env var
→ `backend/ARCHITECTURE.md` — env vars / settings section.
→ `docs/config_and_env.md` — env vars table.
Format: `KEY_NAME` — purpose · default · whether optional.

### New auth flow or role
→ `backend/ARCHITECTURE.md` — auth section.
→ Root `ARCHITECTURE.md` — only if the role is system-wide (adds a row to the cross-cutting auth table).

### New portal (from planned list)
1. Run `/new-portal <name>` — scaffolds folder + scoped `CLAUDE.md` + layout + sample page.
2. `frontend/ARCHITECTURE.md` — add portal to portal inventory.
3. `docs/portals.md` — update the inventory row (status: ✅ / 🟡 / ⬜);
   root `CLAUDE.md` carries no portal list.
4. `docs/features_delivered.md` — add new portal section.

### New MSW handler group
→ `frontend/ARCHITECTURE.md` — note in MSW/mock section.

### New known failure mode / debug symptom
→ `backend/ARCHITECTURE.md` or `frontend/ARCHITECTURE.md` (whichever subsystem owns it).
Format: symptom | exact file or tool to open.

### Major dependency version bump
→ The scoped `ARCHITECTURE.md` for the subsystem that uses it.

---

## Entry formats

### Backend route entry (backend/ARCHITECTURE.md)

```markdown
| `POST /api/pharmacy/dispense/{id}` | FEFO dispensing confirmation | `PharmacyService` |
```

### Frontend portal/page entry (frontend/ARCHITECTURE.md)

```markdown
| Pharmacy — dispense view | `/admin/pharmacy/dispense/[id]` | `pharmacist` role | ✅ Live |
```

### AI endpoint entry — HITL

```markdown
| `POST /api/doctor/ai/soap-generate` | HITL SOAP note stream | `<AIOutputReview>` | Anthropic |
```

### AI endpoint entry — LangGraph / OpenAI

```markdown
| `POST /api/chat/aria` | Aria booking chatbot | `AriaChatGraph` | gpt-5-nano + BM25 RAG |
```

### Env var entry

```markdown
`OPENAI_API_KEY` — Optional. Used by Aria chatbot + health insights pipeline.
When unset, `DemoClient` returns deterministic canned responses.
```

---

## Style rules

- Present tense only: "The service validates…" not "will validate."
- Keep route/component entries to one line where possible.
- Prefer ASCII trees over prose for component hierarchies.
- No changelog entries, rationale, or implementation history — docs describe
  current state only.
- Never delete an existing section without a PR comment explaining why.

---

## PR checklist (copy into every feature PR description)

```
Scoped architecture docs checklist:
- [ ] backend/ARCHITECTURE.md updated (routes / models / jobs / AI / env vars)
- [ ] frontend/ARCHITECTURE.md updated (pages / components / portals)
- [ ] docs/{features_delivered,api_reference,database_schema}.md updated as applicable
- [ ] Root ARCHITECTURE.md updated (only if cross-cutting plumbing changed)
- [ ] docs/portals.md updated (only if new portal added)
- [ ] /doc-feature <feature> run if backfilling docs post-landing
```
