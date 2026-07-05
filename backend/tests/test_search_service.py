"""Tests for search_service — the Meilisearch integration's fail-soft contract.

No Meilisearch instance runs in this test environment, so both functions
must exercise their except-and-continue path (never raise) — the exact
behaviour the module docstring promises for "no Meilisearch in local dev".
"""

from __future__ import annotations

import pytest

from app.services import search_service


@pytest.mark.asyncio
async def test_sync_doctors_to_search_never_raises_without_meilisearch(db):
    await search_service.sync_doctors_to_search(db)  # must not raise


@pytest.mark.asyncio
async def test_search_doctors_returns_empty_list_without_meilisearch():
    assert await search_service.search_doctors("cardiology") == []
