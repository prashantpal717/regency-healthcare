"""LangGraph-driven health insights generator.

Public entry point: :func:`app.services.health_insights_service.regenerate`.

Pipeline (see graph.py):
    gather_data → score → summarise → persist → END

The graph is intentionally narrow — one DB read, two OpenAI calls (score
+ summary), one DB write. No tools, no agents, no retries inside the
graph itself; the surrounding service handles fallbacks. Token usage
stays under ~1 200 tokens total per regeneration.
"""
