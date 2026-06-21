# AI Analytics Platform — Phase 1: Platform & Architecture Research

**Status:** Research only. No code, dependency, or architecture has been
finalised. This document grounds the design choices we'll make in Phase 2.
**Author role:** Research analyst (grounded comparison, not vendor
marketing).
**Date:** 2026-06-21
**Inputs carried forward from Phase 0:** single shared DB/credential for all
147 tables (no isolation substrate), HR Copilot as the existing safe
grounded-snapshot pattern, LangGraph already in production (Aria), no
AWS/Bedrock today, no Langfuse, self-hosting in India.

> **How to read the verdicts.** Each platform/pattern section ends in an
> explicit **Verdict** — either "applicable pattern for us" (and which part)
> or "not applicable, and why." The maturity framework (Level 2 = NL-to-SQL;
> Level 3 = autonomous investigative agent) is applied honestly: where a
> vendor's public material does not substantiate a Level-3 claim, this is
> stated as **unverified** rather than repeated as fact. "Agent washing" is
> rampant in this category in 2026 ([Gartner](https://www.gartner.com/en/documents/6819934)),
> so the bar here is evidence, not press release.

---

## 0. The maturity framework, restated as a usable test

The practical, vendor-neutral test for Level 3 (from
[Gartner's 2026 agentic-analytics guidance](https://www.tellius.com/resources/blog/best-ai-data-analysis-agents-in-2026-12-platforms-compared-for-nl-to-sql-autonomous-investigation-and-governance)):

> *When a KPI moves unexpectedly, does the platform detect it, investigate
> which factors contributed, quantify each driver's impact, and deliver a
> finished explanation **without being asked**? A platform that requires a
> human to notice the anomaly, open a dashboard, and type a question is not
> agentic — regardless of the marketing.*

By that test, **almost everything shipping in 2026 is Level 2** (excellent
NL-to-SQL grounded in a semantic layer) with **early, bounded Level-3
features** bolted on ("research mode", "deep analysis"). That asymmetry is
the single most important finding of this phase and directly shapes our
pilot scope (see §9).

---

## 1. Hex.tech — semantic layer + governed context store

**How it grounds answers.** Hex separates *context curation* from *querying*.
**Context Studio** (GA Jan 2026) is a governed store where data teams define
**semantic models** — metrics with **deterministic SQL generation** — plus
endorsements and workspace guides, then observe/test/improve agent behaviour
from one place
([Context Studio](https://hex.tech/product/context-studio/),
[blog](https://hex.tech/blog/introducing-context-studio/)). Agents are
steered to prefer endorsed, semantically-modelled data.

**Multi-persona, not one general agent.** Three scoped agents:
- **Threads** — self-serve conversational Q&A for non-technical users,
  prioritising endorsed/semantic data
  ([Threads](https://hex.tech/product/threads/)).
- **Notebook Agent** — code gen / debugging / EDA across SQL, Python, R for
  technical users.
- **Modeling Agent** — restricted to *curating the semantic model itself*
  ([AI in Hex](https://hex.tech/capability/ai/)).

**Access boundaries / permissions.** Workspace-level controls can enable or
disable AI entirely; curation/endorsement is a governance gate; per the
brief, Hex holds zero-retention agreements with model providers. The
boundary is **governance- and workspace-scoped**, not per-domain DB
credentials — Hex trusts the warehouse's own grants underneath.

**Maturity.** **Level 2, well-executed**, trending toward Level 3 via
agent-performance observability (it improves answers over time, but a human
still drives the question). No public evidence of unprompted
anomaly→driver→narrative autonomy.

**Borrowable for us (self-hosting in India).** We can't buy Hex (SaaS), but
three ideas port cleanly: (a) **separate context curation from querying** —
a reviewed semantic/metric store is the backbone of "no hallucination";
(b) the **persona-split** maps almost 1:1 onto our orchestrator's need for
distinct agents (a leadership Q&A agent vs. a semantic-model-curation agent
that is the *only* thing allowed to edit metric definitions);
(c) **observability of agent answers as a first-class surface** (our
self-hosted Langfuse role).

**Verdict — applicable pattern for us.** Borrow: the **certified semantic
layer as the grounding substrate**, the **read/curate separation** (only a
restricted agent may change metric definitions), and **workspace-level AI
kill-switch**. Do *not* assume its provider zero-retention posture covers
us — we self-host inference (Bedrock in-region) precisely to avoid that
dependency.

---

## 2. ThoughtSpot (Spotter) — coordinated suite of specialized agents

**How it grounds answers.** Spotter is search/NL analytics bound to a
**governed semantic layer ("Spotter Semantics")**, and as of 2026 natively
integrates **Snowflake Semantic Views** so the model definitions live in the
warehouse
([Agents](https://www.thoughtspot.com/product/agents),
[Snowflake integration, Jun 2026](https://www.globenewswire.com/news-release/2026/06/02/3305548/0/en/ThoughtSpot-Expands-Governed-Enterprise-AI-with-Snowflake-Cortex-AI-and-Semantic-Views.html)).

**Multiple specialized agents (the closest market analogue to our design).**
Rather than one general agent, ThoughtSpot ships **Spotter** (Q&A),
**SpotterModel** (NL curation of the semantic model), **SpotterViz**
(dashboard/Liveboard assembly), and **SpotterCode** (embedding/devtooling)
([TechTarget](https://www.techtarget.com/searchbusinessanalytics/news/366636078/ThoughtSpot-automates-full-platform-with-new-Spotter-agents)).
This **task-specialised decomposition** is exactly the principle behind our
per-domain sub-agents — specialise the agent, narrow its blast radius.

**Access boundaries / permissions.** Inherits the governed semantic layer +
the underlying warehouse's object security. Boundary is **semantic-layer +
warehouse RBAC**, again not per-agent DB credentials.

**Maturity.** Marketed as "verifiable, no-hallucination" and now with a
**query engine for nested/derived/multi-step questions** — that multi-step
capability is the genuine step toward Level 3. But the public material does
not demonstrate *unprompted* investigation; treat "no-hallucination" as a
**design goal grounded in the semantic layer, not a guarantee**. Net:
**strong Level 2, credible early multi-step; full Level-3 autonomy
unverified.**

**Borrowable for us.** The **multi-agent specialisation pattern** validates
our architecture from a market leader. The **separation of a "curate the
model" agent (SpotterModel) from the "answer questions" agent (Spotter)**
reinforces the same read/curate split Hex shows — and maps onto our hard
rule that semantic/metric definitions are reviewed artefacts, not
LLM-editable at query time.

**Verdict — applicable pattern for us.** Borrow the **coordinated
specialised-agent topology** (it's the strongest external endorsement of our
multi-agent direction) and the **explicit separation between question-answering
and model-curation agents**. Not buyable; the grounding/permission ideas are
the takeaway.

---

## 3. Snowflake Cortex Analyst / Cortex Agents — NL-to-SQL inside the security boundary

**How it grounds answers.** NL-to-SQL grounded in a **semantic model**
(originally a lightweight YAML of tables/columns/relationships/business
terms; Snowflake now steers new builds to **Semantic Views** living in the
DB) — the explicit fix for "schemas alone lack business-process and metric
definitions"
([Cortex Analyst docs](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst),
[semantic model spec](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst/semantic-model-spec)).

**The single most relevant architectural idea for us: runs inside the
warehouse's own security boundary.** Cortex Analyst executes within
Snowflake, so the user's existing **roles/grants/row-access policies** apply
to the generated query automatically — the LLM cannot read what the calling
identity cannot read. **This is the database-credential-level isolation
Section 2 demands**, achieved by making the data layer (not the prompt) the
enforcer. Our Phase 0 finding (one shared credential, no RLS) is the exact
*opposite* of this posture — so Cortex Analyst is the clearest blueprint for
what we must build ourselves.

**Bring-your-own-LLM.** Cortex Analyst uses Snowflake-hosted LLMs (Llama,
Mistral) and can optionally use Azure-hosted OpenAI; via **Cortex Agents** it
follows custom orchestration instructions
([Cortex Analyst docs](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst)).
This validates our **model-agnostic** requirement (Section 3) as a
mainstream pattern.

**Maturity.** **Level 2 by design** — a precise, governed talk-to-your-data
REST endpoint. Cortex *Agents* add tool-use/orchestration, nudging toward
multi-step, but the headline product is deterministic NL-to-SQL.

**Borrowable for us.** Two big ones: (a) **"the data layer enforces access,
not the prompt"** — we replicate this with per-domain least-privilege DB
roles (Postgres grants/RLS) + a portable app-layer permission check (our
SQLite parity requirement); (b) **semantic model as a reviewed artefact** —
metric definitions captured as governed objects, not invented per query.

**Verdict — applicable pattern for us (highest-value reference).** Borrow
the **in-boundary execution philosophy** and the **semantic-model-as-governed-object**
model. It's the cleanest answer to our hardest principle (defense-in-depth
isolation). We re-implement it on Postgres/SQLite since we can't run inside
Snowflake.

---

## 4. Databricks AI/BI Genie — NL-to-SQL over the lakehouse, with an emerging research mode

**How it grounds answers.** A **Genie Space** is a domain-scoped NL chat
curated with **Unity-Catalog-registered datasets**, example SQL, SQL
expressions for business semantics, and instructions; it returns SQL +
results + viz. It uses **chain-of-thought** to decompose a question
(identify columns/instructions → plan SQL → assemble)
([Genie Spaces docs](https://docs.databricks.com/aws/en/genie/),
[best practices](https://docs.databricks.com/aws/en/genie/best-practices)).

**Domain scoping is a real, named primitive.** The **per-Space** model is
itself a domain boundary — each Space is curated to one business domain with
its own datasets and instructions. That is conceptually our **per-domain
sub-agent**, expressed as configuration. Underneath, **Unity Catalog
governance** applies access control to the data the Space can touch.

**Access boundaries / permissions.** Two layers: **Space scope** (which
datasets a Space sees) + **Unity Catalog** object/row governance. Again,
the *data catalog* enforces, not the prompt.

**Maturity.** Mostly **Level 2**, but Databricks is among the more credible
toward Level 3: 2026 release notes add an **Agent mode / Research Agent**
for "complex, exploratory questions that investigate causes and patterns,"
with curated starter questions, plus a **managed MCP server** so other
agents can query Genie
([2026 release notes](https://docs.databricks.com/aws/en/ai-bi/release-notes/2026)).
The investigative depth of "Research Agent" is **not fully substantiated in
public docs** — treat as **early/beta Level-3**, not proven.

**Borrowable for us.** (a) The **per-Space = per-domain** boundary expressed
as curated config validates our sub-agent-per-domain split; (b) **MCP server
as the clean machine interface** to a domain agent is a pattern worth
copying for how our orchestrator calls sub-agents; (c) **two-tier scoping**
(space scope + catalog governance) maps onto our intended (sub-agent
scope + DB grant) two-tier defense.

**Verdict — applicable pattern for us.** Borrow the **per-domain curated
"space"** as the mental model for each sub-agent, and the **two-tier scope +
governance** layering. The Research-Agent direction is encouraging for our
Level-3 ambition but is not a dependency we can lean on.

---

## 5. Microsoft Power BI + Copilot — the "what not to aim for" baseline

**How it grounds answers.** Copilot layers NL assistance onto existing
semantic models, reports, and dashboards — it answers about and helps
*author* reports rather than autonomously investigating
([Copilot overview](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-introduction)).
Microsoft is candid about the limits.

**Documented limitations that matter to us.**
- **English only** — multilingual "isn't officially supported"
  ([ask-data-question docs](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-ask-data-question)).
  Our **bilingual-by-default** requirement (Section 2) rules this out as a
  model to imitate.
- **Cannot generate new insights** — "can't currently answer questions that
  require … anomaly detection, forecasting, or finding key influencers."
  That is **explicitly sub-Level-2-for-investigation** — the opposite of our
  Level-3 goal.
- **Regional gaps** — standalone Copilot is **not yet available in India
  West** among other regions — a pointed reminder that **SaaS Copilots and
  data-residency don't always align**, reinforcing our self-host decision.
- Requires heavily prepared semantic models or it is "generic at best and
  dangerously wrong at worst."

**Maturity.** **Level 1–2 assistant.** Useful, governed, but assistive — not
investigative.

**Verdict — not applicable as a target (useful as a floor).** It usefully
confirms three of our non-negotiables by counter-example: **bilingual,
in-region, and beyond-dashboard investigation**. We aim explicitly *higher*
than this baseline; its one transferable lesson is "no semantic prep → wrong
answers," i.e. the semantic layer is mandatory.

---

## 6. Open-source text-to-SQL + RAG (Vanna.ai, WrenAI) — the inspectable references

These matter because, unlike the SaaS above, **the code is inspectable** —
so we can study real guardrail implementations, not marketing.

**Vanna.ai.** RAG-based text-to-SQL: it retrieves schema snippets + docs +
prior question/SQL pairs at runtime to ground generation, abstracting
embeddings/prompt/schema-alignment. **Vanna 2.0** adds enterprise
**lifecycle hooks** — quota checks, custom logging, **content filtering at
key points in the request lifecycle**
([Vanna GitHub](https://github.com/vanna-ai/vanna)). Limitations are openly
noted: **no formal business-logic layer** (relies on prompt + example
curation) and **manual governance**.

**WrenAI (Apache-2.0).** Positions itself as an **open context/semantic
layer for agents**, with **correctness primitives as first-class**: rich
schema retrieval, **dry-plan validation**, **structured errors with hints
fed back to the LLM**, value profiling, and an **eval runner**; it
**validates generated SQL by executing/dry-running it and loops errors back
for repair**
([WrenAI GitHub](https://github.com/Canner/WrenAI),
[Wren vs Vanna](https://www.getwren.ai/post/wren-ai-vs-vanna-the-enterprise-guide-to-choosing-a-text-to-sql-solution)).

**Maturity.** Both **Level 2** (text-to-SQL). WrenAI's eval+validation
discipline is the more enterprise-ready of the two; Vanna is the simpler,
faster-to-stand-up RAG harness.

**Borrowable for us (the most directly reusable engineering of the lot).**
- **WrenAI's validate-by-dry-run + structured-error-repair loop** is exactly
  our **query-validator node** (Section 4 appendix), and crucially it's a
  *correctness* mechanism that complements — not replaces — our
  *security* SELECT-only allow-list. Borrow both: dry-run for correctness,
  allow-list parse for safety.
- **Vanna's lifecycle hooks** (quota, logging, content filtering) map onto
  our **guardrail gateway + audit-log node** insertion points.
- **RAG over (schema + curated example Q→SQL pairs)** is a cheap accuracy
  win that pairs with the certified semantic layer.
- Inspectable licences (Apache-2.0 WrenAI) mean we can read/borrow patterns
  directly rather than reverse-engineer SaaS.

**Verdict — applicable pattern for us (borrow code-level patterns).**
Specifically: **WrenAI-style dry-plan validation + error-repair loop** for
the query validator, and **Vanna-style lifecycle hooks** for guardrail/audit
insertion. We do **not** adopt either wholesale — neither gives us the
per-domain credential isolation we must build, and both default to a single
DB connection like our current monolith.

---

## 7. LangGraph **Deep Agents** — evaluated specifically for our orchestrator

**What it is.** A standalone, "batteries-included" agent harness
(`deepagents`) on the **LangGraph runtime**, bundling: a **planning tool
(`write_todos`)**, a **virtual filesystem** (`read_file/write_file/edit_file/
ls/glob/grep`), **sandboxed shell**, a **`task` tool to spawn sub-agents**,
and **context management** (auto-summarisation, offloading large outputs to
files)
([Deep Agents overview](https://docs.langchain.com/oss/python/deepagents/overview),
[GitHub](https://github.com/langchain-ai/deepagents),
[LangChain blog](https://www.langchain.com/blog/deep-agents)). It is the
pattern behind Claude Code / Deep Research-style products
([MarkTechPost, Mar 2026](https://www.marktechpost.com/2026/03/15/langchain-releases-deep-agents-a-structured-runtime-for-planning-memory-and-context-isolation-in-multi-step-ai-agents/)).

**Why it maps onto us.** Our domain sub-agents (clinical/billing/ops/HR) are
a natural fit for deep-agent sub-agent **delegation**, and the **planning
loop** is what a genuinely cross-domain leadership question needs (e.g.
"compare Q1→Q2 across branches and correlate with staffing"). That's the
Level-3 shape — decompose, dispatch to domains, synthesise.

Now the three questions the brief poses, answered with reasoning:

### Q1 — Planner only for complex/cross-domain questions, with a fast path for simple lookups?

**Yes — adopt a two-speed orchestrator.** Reasoning:

- A deep-agent planning loop costs multiple extra LLM turns (plan → dispatch
  → reflect → synthesise). For a single-domain lookup ("how many OPD
  appointments in Kanpur yesterday?") that overhead is pure latency and cost
  with no accuracy benefit — and on real-data paths it also multiplies the
  number of in-region Bedrock calls we pay a residency premium on (see §8).
- Conversely, forcing a complex cross-domain question through a single
  NL-to-SQL hop produces exactly the brittle, hallucination-prone behaviour
  we're trying to avoid.
- We already have the classifier to route on: Aria's `classify_intent` node
  is the proven in-repo precedent. The orchestrator should classify
  **single-domain vs. multi-domain / investigative**, then route:
  - **Fast path** → one domain sub-agent, direct grounded query (the HR
    Copilot pattern), no planner.
  - **Planner path** → deep-agent-style plan → fan-out to multiple domain
    sub-agents → synthesise.
- This mirrors what the market is converging on: Databricks' split between
  ordinary Genie answers and **"Agent / Research" mode** for exploratory
  questions is the same two-speed idea.

**Caveat to validate in Phase 2:** the classifier becomes a correctness- and
cost-critical component; misrouting a cross-domain question to the fast path
yields a confidently-wrong single-domain answer. Mitigate by letting a fast
path **escalate** to the planner when its single domain can't satisfy the
question, rather than answering anyway.

### Q2 — Does the virtual filesystem need the same per-domain boundary as the DB layer?

**Yes — unambiguously, and it is the subtlest data-isolation risk in the
whole design.** Reasoning:

- The deep-agent virtual FS is **shared scratch space for inter-agent
  context**. If the Clinical sub-agent writes intermediate results
  (e.g. a cohort with `patient_id`s and conditions) to a file the Billing
  sub-agent can read, we've **recreated the cross-domain leak at the
  filesystem layer that we just spent the DB-credential design eliminating.**
  Defense-in-depth (Section 2) means the weakest path wins — an isolated DB
  with a shared FS is *not* isolated.
- Good news: the harness supports this. The virtual FS is **pluggable**
  (`StateBackend`, `FilesystemBackend`, `StoreBackend`, **`CompositeBackend`**)
  and **`CompositeBackend` supports per-path read/write permission rules**
  ([Deep Agents overview](https://docs.langchain.com/oss/python/deepagents/overview)).
  So per-domain FS namespaces with deny-cross-read rules are achievable.
- **But the default is unsafe for us:** `StateBackend` keeps an **ephemeral
  filesystem in LangGraph state for a single thread**, shared across the
  sub-agents in that thread. Out of the box, sub-agents in one
  investigation **share the FS**. We must *not* run the default — we must
  configure per-domain namespaces (or per-domain backends) with explicit
  cross-read denial, and treat any file carrying PHI/financial rows as
  domain-tagged and non-exportable except through the **output filter**.
- Stronger still: the orchestrator (planner) should receive only
  **already-filtered, aggregated** results from each domain agent, never the
  raw domain scratch files. I.e. the FS boundary should be *one-way through
  the output filter*, not a shared bus.

**Verdict on Q2: the FS must carry the same per-domain isolation as the DB,
enforced via `CompositeBackend` permission rules (or separate per-domain
stores), with raw domain files never readable across domains and only
filter-sanitised summaries crossing into the orchestrator's context.**

### Q3 — Is `deepagents` mature enough for production against our compliance bar, or borrow the pattern and build on LangGraph ourselves?

**Borrow the pattern; implement the orchestration directly on LangGraph,
selectively reusing `deepagents` primitives — do not adopt the full harness
as our security boundary.** Reasoning:

- **Maturity / stability.** `deepagents` is **pre-1.0** (current line ~v0.6.x,
  with the v0.6 release itself changing internals like checkpoint/DeltaChannel
  handling)
  ([Deep Agents v0.6](https://www.langchain.com/blog/deep-agents-0-6),
  [PyPI](https://pypi.org/project/deepagents/)). It's "production-ready" in
  LangChain's framing, but a fast-moving pre-1.0 dependency at the **center
  of a DPDP/CERT-In-regulated data path** is a liability — breaking changes
  would force re-validation of our isolation guarantees.
- **Opinionation vs. control.** The harness bundles a **sandboxed shell
  (`execute`)** and broad filesystem tools by default. For us those are
  *attack surface*, not features — a healthcare analytics agent has no
  business with arbitrary shell. We want the *minimum* tools (scoped
  read-only DB query + nothing else), which argues for assembling our own
  graph from LangGraph's `create_agent`/`StateGraph` primitives (which we
  already run for Aria) rather than inheriting a kitchen-sink runtime.
- **Auditability.** Our audit requirement (role + generated SQL + result
  hash, immutable) needs the audit node to fire deterministically on every
  transition. Owning the LangGraph graph gives us that control; a
  higher-level harness abstracts the transitions we most need to instrument.
- **What we DO reuse:** the **design patterns** (`write_todos`-style explicit
  planning, `task`-style sub-agent delegation, virtual-FS-with-permissions
  for inter-agent context) and, where cleanly separable, the **`CompositeBackend`
  permissioned filesystem** primitive — because re-implementing a correct
  permissioned virtual FS from scratch is wasteful if we can vendor just that
  piece behind our own interface.

**Verdict on Q3: pattern yes, full harness no.** Build the orchestrator on
LangGraph (consistent with the existing Aria graph), reuse Deep Agents'
*ideas* and, at most, isolated *primitives* (permissioned FS), keep the tool
surface minimal, and keep the audit/isolation enforcement in code we own and
can certify.

**Overall Deep Agents verdict — applicable pattern, not applicable as a
turnkey dependency.**

---

## 8. Cross-cutting finding: in-region inference constrains model choice (Section 2 ↔ Section 3 tension)

Phase 0 flagged that "India data residency" had nothing to verify against.
Phase 1 surfaces the concrete trade-off we'll have to make:

- Claude (and other) models are available on **Bedrock in ap-south-1
  (Mumbai)**, but the **newest models are offered via Global cross-Region
  Inference (CRIS) by default, which routes requests across regions** — that
  violates strict in-region residency. A **Regional (in-region) endpoint**
  exists and keeps requests in ap-south-1, but carries a **~10% pricing
  premium** and may lag on the very newest model IDs
  ([AWS: Claude in India via Bedrock](https://aws.amazon.com/blogs/machine-learning/access-anthropic-claude-models-in-india-on-amazon-bedrock-with-global-cross-region-inference/),
  [Bedrock model-by-region docs](https://docs.aws.amazon.com/bedrock/latest/userguide/models-regions.html)).

**Implication for our design:** the model-config abstraction (Section 3) must
encode **endpoint geography as a first-class, enforced attribute**, not just
a model name — and the production allowlist must **fail closed** if a
configured model resolves to a global/cross-region endpoint on a real-data
path. This also strengthens the **two-speed orchestrator** case (§7 Q1):
fewer planner turns = fewer premium in-region calls.

---

## 9. Comparison summary

| Platform / pattern | Grounding | Access boundary | Maturity (honest) | Top borrowable idea |
|---|---|---|---|---|
| **Hex** | Context Studio semantic layer; deterministic SQL from metrics | Workspace + governance; warehouse grants underneath | **L2**, observ. trending L3 | Read/curate split; semantic layer + answer observability |
| **ThoughtSpot Spotter** | Spotter Semantics / Snowflake Semantic Views | Semantic layer + warehouse RBAC | **L2 + early multi-step**; full L3 unverified | Coordinated **specialised-agent topology** (validates ours) |
| **Snowflake Cortex Analyst** | Semantic model/Views (YAML→Views) | **Runs in warehouse boundary — grants/RLS enforce** | **L2** (Agents add orchestration) | **Data layer enforces access, not the prompt** ⭐ |
| **Databricks Genie** | Per-Space curated UC datasets; CoT decomposition | Space scope + **Unity Catalog** governance | **L2**, **Research/Agent mode = early L3** | Per-domain "space"; MCP machine interface; 2-tier scope |
| **Power BI Copilot** | Existing semantic models/reports | M365 / dataset perms | **L1–L2 assistant** | Counter-example: confirms bilingual + in-region + investigative bar |
| **Vanna.ai** | RAG over schema/docs/Q→SQL | Single DB conn; lifecycle hooks | **L2** | Lifecycle hooks for guardrail/audit insertion |
| **WrenAI** | Open semantic/context layer; correctness primitives | Single DB conn | **L2 (enterprise-grade)** | **Dry-plan validation + structured error-repair loop** ⭐ |
| **LangGraph Deep Agents** | (Orchestration, not grounding) | Pluggable permissioned virtual FS | Pre-1.0 harness; pattern proven | **Planner + sub-agent delegation + permissioned FS** ⭐ |

⭐ = the three patterns we should treat as load-bearing for our build.

---

## 10. Recommendation

**Yes — our orchestrator should adopt a Deep-Agents-style planning/delegation
pattern, but selectively and only on the complex path, implemented directly
on LangGraph (not via the `deepagents` harness as a turnkey dependency).**

Concretely, where each borrowed pattern lands in the architecture we'll
finalise in Phase 2:

1. **Grounding (from Cortex Analyst + Hex + ThoughtSpot):** a **reviewed
   semantic/metric layer** is the foundation. Numbers come from certified
   metric definitions, not free-form schema guessing. A **restricted
   model-curation path** (à la SpotterModel / Hex Modeling Agent) is the
   *only* thing allowed to change definitions — never the query-time agent.

2. **Isolation (from Cortex Analyst, re-implemented for us):** "the data
   layer enforces access, not the prompt" — per-domain least-privilege DB
   roles (Postgres grants + RLS) **and** a portable app-layer permission
   check for SQLite parity. The Phase-0 single-credential reality is the
   thing this directly replaces.

3. **Orchestration (from Deep Agents):** a **two-speed orchestrator** —
   classifier-routed **fast path** (single domain, HR-Copilot-style grounded
   query, no planner) and **planner path** (explicit plan → delegate to
   per-domain sub-agents → synthesise) for cross-domain/investigative
   questions. Reuse the `write_todos`/`task` *ideas*; keep the tool surface
   minimal; own the graph for auditability.

4. **Per-domain context isolation (from Deep Agents Q2):** if/where we use a
   virtual FS for inter-agent context, it must be **`CompositeBackend`-style
   permissioned per domain**, with raw domain files non-readable across
   domains and only **output-filter-sanitised summaries** crossing into the
   orchestrator. Never run the default shared `StateBackend`.

5. **Query validation (from WrenAI + Vanna):** the query-validator node does
   **two distinct jobs** — *security* (parse, SELECT-only, table/join
   allow-list scoped to the agent's domain) **and** *correctness*
   (WrenAI-style dry-run + structured-error repair loop). Vanna-style
   lifecycle hooks are where guardrail + audit fire.

6. **Pilot scope (from the maturity reality, §0):** **target Level 2 first,
   design for Level 3.** Almost every shipping product is Level 2 with bolted
   -on early Level-3; "agent washing" is the category norm. Build the fast
   path + grounded single-domain answers + full isolation/audit first
   (lower risk, faster to guardrail), then turn on the planner path for
   cross-domain investigation once the isolation/audit substrate is proven.
   Attempting full Level-3 autonomy before the isolation layer exists would
   invert the risk order Section 2 demands.

7. **Model layer (from §8):** model-config abstraction encodes **endpoint
   geography**, enforces the in-region Bedrock allowlist, and **fails closed**
   on any non-allowlisted/cross-region resolution for real-data paths — with
   the existing OpenAI key confined to synthetic/seed dev data.

> Phase 2 will turn this into a concrete LangGraph graph design, per-agent
> credential design, semantic-layer design, a pilot-domain recommendation,
> and a numbered rollout plan — validated against (not just templated from)
> the Phase 0 findings and the appendix reference architecture.

---

## Sources

- Hex: [Context Studio](https://hex.tech/product/context-studio/) · [Introducing Context Studio (blog)](https://hex.tech/blog/introducing-context-studio/) · [AI in Hex](https://hex.tech/capability/ai/) · [Threads](https://hex.tech/product/threads/)
- ThoughtSpot: [Agents](https://www.thoughtspot.com/product/agents) · [Spotter](https://www.thoughtspot.com/product/agents/spotter) · [TechTarget: four Spotter agents](https://www.techtarget.com/searchbusinessanalytics/news/366636078/ThoughtSpot-automates-full-platform-with-new-Spotter-agents) · [Snowflake Cortex AI + Semantic Views (Jun 2026)](https://www.globenewswire.com/news-release/2026/06/02/3305548/0/en/ThoughtSpot-Expands-Governed-Enterprise-AI-with-Snowflake-Cortex-AI-and-Semantic-Views.html)
- Snowflake: [Cortex Analyst docs](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst) · [Semantic model spec](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst/semantic-model-spec) · [Semantic view YAML](https://docs.snowflake.com/en/user-guide/views-semantic/semantic-view-yaml-spec)
- Databricks: [Genie Spaces](https://docs.databricks.com/aws/en/genie/) · [Best practices](https://docs.databricks.com/aws/en/genie/best-practices) · [AI/BI + Genie 2026 release notes](https://docs.databricks.com/aws/en/ai-bi/release-notes/2026)
- Power BI: [Copilot overview](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-introduction) · [Ask Copilot questions about your data](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-ask-data-question)
- Open source: [Vanna GitHub](https://github.com/vanna-ai/vanna) · [WrenAI GitHub](https://github.com/Canner/WrenAI) · [Wren vs Vanna](https://www.getwren.ai/post/wren-ai-vs-vanna-the-enterprise-guide-to-choosing-a-text-to-sql-solution)
- Deep Agents: [Overview docs](https://docs.langchain.com/oss/python/deepagents/overview) · [GitHub](https://github.com/langchain-ai/deepagents) · [LangChain blog](https://www.langchain.com/blog/deep-agents) · [v0.6 blog](https://www.langchain.com/blog/deep-agents-0-6) · [PyPI](https://pypi.org/project/deepagents/) · [MarkTechPost (Mar 2026)](https://www.marktechpost.com/2026/03/15/langchain-releases-deep-agents-a-structured-runtime-for-planning-memory-and-context-isolation-in-multi-step-ai-agents/)
- Bedrock / residency: [Claude in India via Bedrock CRIS](https://aws.amazon.com/blogs/machine-learning/access-anthropic-claude-models-in-india-on-amazon-bedrock-with-global-cross-region-inference/) · [Model support by region](https://docs.aws.amazon.com/bedrock/latest/userguide/models-regions.html)
- Maturity / agent washing: [Gartner: Stop Agent-Washing](https://www.gartner.com/en/documents/6819934) · [Tellius: 2026 platforms compared](https://www.tellius.com/resources/blog/best-ai-data-analysis-agents-in-2026-12-platforms-compared-for-nl-to-sql-autonomous-investigation-and-governance)

---

*End of Phase 1 deliverable. Per the project instructions, I am stopping
here and awaiting human review before beginning Phase 2 (synthesis —
architecture proposal & phase-wise build plan). No code has been written and
no architecture has been finalised.*
