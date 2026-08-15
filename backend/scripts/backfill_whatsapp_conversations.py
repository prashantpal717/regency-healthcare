"""Backfill WhatsApp conversations + analytics from existing message history.

Aria-on-WhatsApp Phase 7. Run AFTER ``alembic upgrade head``:

    cd backend && python -m scripts.backfill_whatsapp_conversations

Without this, the Command Centre opens empty on day one and only fills in as
new traffic arrives — every message Phases 1–6 already logged would be invisible
for as long as the retention window. The conversation model is fully derivable
from ``whatsapp_messages`` (wa_id + created_at + direction), so there is no
reason to accept that gap.

Idempotent and resumable
------------------------
It reuses the *same* stitcher the live pipeline uses
(``whatsapp_analytics_service.stitch_pending_messages``), which selects only
rows where ``conversation_id IS NULL``. Consequences worth knowing:

  - Running it twice is safe — the second run finds nothing to do.
  - Interrupting it is safe — re-running resumes exactly where it stopped.
  - It cannot diverge from live behaviour, because it is not a second
    implementation of the boundary rule. A backfill that reconstructed
    conversations its own way would produce history that disagrees with
    everything recorded after it.

Because the stitcher replays in ``created_at`` order and the 24h boundary
depends only on the gap between consecutive messages, replaying history offline
reconstructs precisely the conversations that would have formed live.

Cost: the deterministic analyser only. Ollama enrichment (when
``WHATSAPP_ANALYTICS_MODEL`` is set) is left to the normal sweeper rather than
run over the entire archive in one pass — it would be slow, and the sweeper
picks the rows up on its own schedule anyway.
"""

from __future__ import annotations

import asyncio
import sys

import structlog
from sqlalchemy import func, select

from app.database import AsyncSessionLocal
from app.models.whatsapp_analytics import WhatsAppConversation
from app.models.whatsapp_message import WhatsAppMessage
from app.services import whatsapp_analytics_service

log = structlog.get_logger()

# Bounded per-iteration so one transaction never holds a lock over an entire
# archive; the loop below repeats until the backlog is drained.
_CHUNK = 500


async def _remaining(db) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(WhatsAppMessage)
            .where(WhatsAppMessage.conversation_id.is_(None))
        )
    ).scalar_one()


async def backfill() -> int:
    """Stitch every unassigned message. Returns the number processed."""
    total = 0
    async with AsyncSessionLocal() as db:
        pending = await _remaining(db)
        if not pending:
            print("Nothing to backfill — every message already has a conversation.")
            return 0

        print(f"Backfilling {pending} unassigned WhatsApp message(s)...")
        while True:
            # redis=None: historical messages have no live turn context to
            # collect (it expired long ago, and never existed for pre-Phase-7
            # traffic). Sentiment/intent still come from the deterministic
            # analyser, so backfilled conversations are fully scored.
            done = await whatsapp_analytics_service.stitch_pending_messages(
                db, redis=None, limit=_CHUNK
            )
            if not done:
                break
            total += done
            print(f"  stitched {total}/{pending}...")

        # Close everything whose window has long since lapsed, then analyse.
        closed = await whatsapp_analytics_service.close_stale_conversations(db)
        result = await whatsapp_analytics_service.process_pending(db, redis=None)

        conversations = (
            await db.execute(select(func.count()).select_from(WhatsAppConversation))
        ).scalar_one()

        print(
            f"\nDone. {total} message(s) stitched into {conversations} conversation(s); "
            f"{closed} closed as window-expired; {result['analysed']} analysed."
        )
        leftover = await _remaining(db)
        if leftover:
            print(
                f"WARNING: {leftover} message(s) still unassigned — re-run to resume.",
                file=sys.stderr,
            )
    return total


if __name__ == "__main__":
    asyncio.run(backfill())
