"""AI Analytics platform — multi-agent leadership chat (build milestone M1).

This package houses the LangGraph multi-agent analytics platform described in
``docs/ai-analytics-platform-phase2-build-plan.md``. It is built as **one
architecture, two substrates**: the same graph runs as a local MVP (OpenAI +
synthetic SQLite) and, later, as the in-region production system (Bedrock +
Postgres) by changing only two thin seams:

- :mod:`app.analytics.model_config` — the LLM provider/model/geography seam.
- :mod:`app.analytics.guards` — the fail-closed data-residency guard that
  prevents a non-in-region provider from ever touching real (non-synthetic)
  data.

Milestone scope
---------------
M1 ships the scaffolding only: the model-config seam, the fail-closed guard,
the append-only ``analytics_audit`` table, the ``leadership_analytics`` role,
a minimal LangGraph skeleton (guardrail → stubbed responder), and the
``/api/analytics`` router. Domain sub-agents, the query validator, the
semantic layer, and answer synthesis land in later milestones (M2+).
"""
