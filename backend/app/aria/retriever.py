"""Vectorless RAG retriever for Aria — BM25 over ``regency_knowledge.md``.

Why vectorless?
---------------
The knowledge base is small (~20 chunks) and changes infrequently. Spinning
up a vector store + embedding model would cost more than the entire LLM
budget and add a deploy-time dependency. BM25 over hand-curated chunks is
deterministic, debuggable, and runs in-process with no extra services.

Retrieval pipeline
------------------
1. **HARD ROUTE** — if intent is ``"emergency"`` always return the
   ``RH-EMERGENCY-001`` chunk verbatim. No BM25 scoring.
2. **TRIGGER MATCH** — exact-match the query against each chunk's
   ``TRIGGERS`` list. If any trigger phrase appears in the query, return
   that chunk immediately. Lets curated phrases (e.g. "book appointment")
   short-circuit BM25 noise.
3. **INTENT FILTER** — narrow the search pool to chunks whose ``INTENT``
   metadata overlaps with the predicted intent.
4. **BM25** — score the filtered subset; return top-k joined and trimmed
   to ``MAX_CONTEXT_CHARS``.

Document body augmentation
--------------------------
Each chunk's BM25 body is appended with its ``KEYWORDS`` and
``LANG_ALIASES`` lines so Hindi / Hinglish queries match the same chunks
as English queries without needing a translation step.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document

from app.aria.state import MAX_CONTEXT_CHARS
from app.config import settings


# Regex matches one ``CHUNK_ID: ...`` … to next ``---`` block. We use
# DOTALL so the body can span multiple lines, and a non-greedy match so
# we stop at the *next* delimiter rather than the last one in the file.
_CHUNK_RE = re.compile(
    r"---\s*\n"
    r"CHUNK_ID:\s*(?P<chunk_id>[^\n]+)\n"
    r"INTENT:\s*(?P<intent>[^\n]+)\n"
    r"KEYWORDS:\s*(?P<keywords>[^\n]+)\n"
    r"TRIGGERS:\s*(?P<triggers>[^\n]+)\n"
    r"LANG_ALIASES:\s*(?P<lang_aliases>[^\n]+)\n"
    r"---\s*\n"
    r"(?P<body>.*?)(?=\n---\s*\nCHUNK_ID:|\Z)",
    re.DOTALL,
)


# Purely-instructional chunks whose *body* is example user queries or
# meta-guidance ("how to phrase things"), not Regency facts. They must never
# surface as an answer: their bodies contain phrases like "find a cardiologist
# in Lucknow" that BM25-match real questions and crowd out the actual content
# (e.g. a doctor search returning "I respond best to direct phrasing…"). Kept
# in the file for authoring reference; filtered out of the retrieval pool.
_NON_RETRIEVABLE_CHUNK_IDS: frozenset[str] = frozenset({"RH-INTERACTION-RULES"})


def _parse_triggers(raw: str) -> list[str]:
    """Split the TRIGGERS frontmatter line into a clean list of phrases.

    Phrases in the source file are quoted and comma-separated. We strip
    quotes / whitespace and lowercase so trigger matching is
    case-insensitive without re-lowercasing on every query.
    """
    return [
        p.strip().strip('"').strip("'").lower()
        for p in raw.split(",")
        if p.strip()
    ]


def _parse_intents(raw: str) -> list[str]:
    """Split the INTENT frontmatter line into individual intent labels.

    Some chunks satisfy multiple intents (e.g. RH-PATIENT-PORTAL-001 covers
    ``lab_report``, ``billing``, and ``regency_info``) so we keep a list.
    """
    return [p.strip() for p in raw.split(",") if p.strip()]


def _resolve_knowledge_path() -> Optional[Path]:
    """Locate ``regency_knowledge.md`` across the common runtime layouts.

    The same backend boots from several working directories in practice:
        * ``uvicorn app.main:app`` invoked from ``backend/`` (cwd=backend)
        * ``pytest`` invoked from the repo root
        * Docker entrypoint with cwd=``/app``
    Rather than assume one, we probe a small ordered list of candidates so
    the chatbot stays reachable regardless of how the process is launched.
    """
    configured = Path(settings.ARIA_KNOWLEDGE_PATH)
    here = Path(__file__).resolve()
    # backend/app/aria/retriever.py
    # parents[0] = backend/app/aria, parents[1] = backend/app, parents[2] = backend
    backend_root = here.parents[2]
    repo_root = here.parents[3]

    candidates: list[Path] = []
    if configured.is_absolute():
        candidates.append(configured)
    else:
        candidates.extend([
            Path.cwd() / configured,             # honour cwd (uvicorn from backend/)
            backend_root / configured,           # canonical layout
            repo_root / configured,              # legacy / monorepo fallback
            repo_root / "backend" / configured,  # explicit backend prefix
        ])

    for p in candidates:
        try:
            if p.exists() and p.is_file():
                return p.resolve()
        except OSError:
            continue
    return None


@lru_cache(maxsize=1)
def _load_documents() -> list[Document]:
    """Read and parse the markdown knowledge base into ``Document`` objects.

    Cached so the file is only parsed once per process. Returns an empty
    list when the file can't be located; callers (``warmup()``,
    ``retrieve()``) treat the empty list as "knowledge base offline" and
    fall back to the helpline message defined in the system prompt.
    """
    path = _resolve_knowledge_path()
    if path is None:
        return []

    raw = path.read_text(encoding="utf-8")
    docs: list[Document] = []
    for match in _CHUNK_RE.finditer(raw):
        chunk_id     = match.group("chunk_id").strip()
        intents      = _parse_intents(match.group("intent"))
        keywords     = match.group("keywords").strip()
        triggers_raw = match.group("triggers").strip()
        lang_aliases = match.group("lang_aliases").strip()
        body         = match.group("body").strip()

        # Augment the searchable body with keywords + Hindi aliases so a
        # query like "गुर्दे की पथरी" still scores against the kidney chunk.
        bm25_body = "\n".join([body, "KEYWORDS:", keywords, "ALIASES:", lang_aliases])

        docs.append(
            Document(
                page_content=bm25_body,
                metadata={
                    "chunk_id":   chunk_id,
                    "intents":    intents,
                    "triggers":   _parse_triggers(triggers_raw),
                    "body":       body,           # original markdown, for prompt injection
                },
            )
        )
    return docs


@lru_cache(maxsize=1)
def _build_retriever() -> Optional[BM25Retriever]:
    """Build a singleton BM25 retriever over the full knowledge base."""
    docs = _load_documents()
    if not docs:
        return None
    return BM25Retriever.from_documents(docs, k=3)


def _hard_emergency_chunk() -> Optional[Document]:
    """Locate the ``RH-EMERGENCY-001`` chunk for the emergency hard-route."""
    for doc in _load_documents():
        if doc.metadata.get("chunk_id") == "RH-EMERGENCY-001":
            return doc
    return None


def _trigger_hit(query_lower: str, docs: list[Document]) -> Optional[Document]:
    """Return the first document whose trigger list contains the query.

    Triggers are short curated phrases; matching by substring rather than
    full-string equality lets "i need to book appointment" still hit a
    trigger of "book appointment".
    """
    for doc in docs:
        if doc.metadata.get("chunk_id") in _NON_RETRIEVABLE_CHUNK_IDS:
            continue
        for trig in doc.metadata.get("triggers", []):
            if trig and trig in query_lower:
                return doc
    return None


def _filter_by_intent(docs: list[Document], intent: str) -> list[Document]:
    """Return docs whose ``intents`` metadata contains the predicted intent.

    Falls back to the full list when no chunk matches — better to BM25 over
    everything than to return nothing and force the helpline message.
    """
    matches = [d for d in docs if intent in d.metadata.get("intents", [])]
    return matches or docs


def retrieve(query: str, intent: str, lang: str = "en") -> str:
    """Return BM25-ranked context for the user query, capped at MAX_CONTEXT_CHARS.

    Parameters
    ----------
    query
        The user's most recent message (any language).
    intent
        Predicted intent label from :func:`classify_intent_node`. Drives
        the emergency hard-route and the intent filter before BM25.
    lang
        ISO 639-1 language code. Currently unused for scoring (aliases are
        already in the document body) but kept on the signature for future
        per-language re-rankers.
    """
    docs = _load_documents()
    if not docs:
        return ""

    # 1. Emergency hard route — life-safety always wins over relevance.
    if intent == "emergency":
        em = _hard_emergency_chunk()
        if em:
            return em.metadata["body"][:MAX_CONTEXT_CHARS]

    query_lower = query.lower().strip()

    # 2. Trigger phrase match — short-circuits BM25 for curated queries.
    hit = _trigger_hit(query_lower, docs)
    if hit:
        return hit.metadata["body"][:MAX_CONTEXT_CHARS]

    # 3 + 4. Intent-filtered BM25 search. Instructional/meta chunks are
    # dropped from the answer pool so their example-query bodies can't
    # out-rank real facts (fall back to the unfiltered pool only if the
    # exclusion would otherwise empty it).
    pool = [
        d for d in _filter_by_intent(docs, intent)
        if d.metadata.get("chunk_id") not in _NON_RETRIEVABLE_CHUNK_IDS
    ] or _filter_by_intent(docs, intent)
    retriever = BM25Retriever.from_documents(pool, k=min(3, len(pool)))
    ranked = retriever.invoke(query)

    joined = "\n\n---\n\n".join(d.metadata.get("body", d.page_content) for d in ranked)
    return joined[:MAX_CONTEXT_CHARS]


def warmup() -> int:
    """Pre-load the knowledge base into memory. Returns the chunk count.

    Called once from the FastAPI lifespan so the first user request doesn't
    pay the parse cost. Returns the number of chunks for the startup log.
    """
    return len(_load_documents())


def diagnostics() -> dict:
    """Return everything needed to debug a missing / empty knowledge base.

    Exposed via ``GET /api/aria/health`` so operators can verify the file
    was found and parsed without having to attach a debugger.
    """
    path = _resolve_knowledge_path()
    docs = _load_documents()
    sample_ids = [d.metadata.get("chunk_id") for d in docs[:5]]
    return {
        "knowledge_path_configured": settings.ARIA_KNOWLEDGE_PATH,
        "knowledge_path_resolved": str(path) if path else None,
        "knowledge_exists": path is not None,
        "chunks_loaded": len(docs),
        "sample_chunk_ids": sample_ids,
    }
