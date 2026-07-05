"""Meilisearch integration for full-text doctor search.

- ``sync_doctors_to_search()`` — bulk-index all active doctors. Called
  during ``make seed`` to populate the search index.
- ``search_doctors()`` — full-text query against the ``doctors`` index.
  Returns a list of hit dicts matching the ``DoctorSearchResult`` schema.

When ``MEILISEARCH_URL`` is not configured, both functions are no-ops so
the app runs without Meilisearch in local dev.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.specialty import Specialty

log = structlog.get_logger()

_INDEX_NAME = "doctors"


async def sync_doctors_to_search(db: AsyncSession) -> None:
    """Sync all active doctors to Meilisearch. Called during seed."""
    try:
        from meilisearch_python_sdk import AsyncClient

        rows = (
            await db.execute(
                select(Doctor, Specialty, Hospital)
                .join(Specialty, Doctor.specialty_id == Specialty.id)
                .join(Hospital, Doctor.hospital_id == Hospital.id)
                .where(Doctor.is_active.is_(True))
            )
        ).all()

        documents = [
            {
                "id": str(r.Doctor.id),
                "full_name": r.Doctor.full_name,
                "qualification": r.Doctor.qualification,
                "experience_years": r.Doctor.experience_years,
                "specialty_name_en": r.Specialty.name_en,
                "specialty_slug": r.Specialty.slug,
                "hospital_name_en": r.Hospital.name_en,
                "hospital_city": r.Hospital.city,
                "consultation_fee_inr": r.Doctor.consultation_fee_inr,
                "rating": float(r.Doctor.rating),
                "photo_initials": r.Doctor.photo_initials,
            }
            for r in rows
        ]

        async with AsyncClient(settings.MEILISEARCH_URL, settings.MEILISEARCH_KEY) as client:
            try:
                await client.create_index(_INDEX_NAME, primary_key="id")
            except Exception:
                pass  # index already exists

            index = client.index(_INDEX_NAME)
            await index.update_searchable_attributes(
                ["full_name", "qualification", "specialty_name_en", "hospital_name_en", "hospital_city"]
            )
            # Reseeds regenerate doctor UUIDs, so an upsert-only sync leaves
            # every previous generation behind as ghost search hits (observed
            # 2026-07-05: 616 indexed docs vs 245 real doctors, and stale ids
            # 404ing on click). Clearing first makes the index mirror the
            # query above; Meilisearch executes queued tasks per index in
            # submission order, so the delete always lands before the add.
            await index.delete_all_documents()
            await index.add_documents(documents)

        log.info("meilisearch_sync_done", count=len(documents))
    except Exception as exc:
        log.warning("meilisearch_sync_failed", error=str(exc))


async def search_doctors(q: str) -> list[dict[str, Any]]:
    """Full-text search via Meilisearch. Falls back to empty list on error."""
    try:
        from meilisearch_python_sdk import AsyncClient

        async with AsyncClient(settings.MEILISEARCH_URL, settings.MEILISEARCH_KEY) as client:
            index = client.index(_INDEX_NAME)
            results = await index.search(q, limit=20)
            return results.hits  # type: ignore[return-value]
    except Exception as exc:
        log.warning("meilisearch_search_failed", error=str(exc))
        return []
