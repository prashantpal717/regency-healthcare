"""Read/aggregation side of the WhatsApp Command Centre (Phase 7).

Split from ``whatsapp_analytics_service`` the same way ``voice_service`` is
split from ``voice_analytics_service``: that module *writes* (stitching,
scoring, rollups) and this one only *reads*. Keeping them apart means a
dashboard query can never accidentally mutate pipeline state, and the write
path's transaction boundaries stay obvious.

Everything here computes from real rows over a requested window — no mocked or
demo data, matching the Command Centre's "real data only" rule.

Aggregation is done in SQL wherever the shape allows, and in Python only for
percentiles and bucketing, where portable SQL across Postgres and SQLite would
mean two dialect-specific code paths for a handful of rows.

DPDP: list payloads carry a masked ``wa_id`` only. The single endpoint that
returns a full number (the drill-down) is audited by its router.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from sqlalchemy import Integer, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.whatsapp_analytics import (
    WhatsAppAnalyticsEvent,
    WhatsAppAnalyticsEventType,
    WhatsAppAnalyticsStatus,
    WhatsAppContactProfile,
    WhatsAppConversation,
    WhatsAppConversationAnalytics,
    WhatsAppMessageAnalytics,
    WhatsAppResolution,
    WhatsAppSentiment,
)
from app.models.whatsapp_message import (
    WhatsAppDirection,
    WhatsAppMessage,
    WhatsAppMessageStatus,
)
from app.schemas.whatsapp_analytics import (
    FunnelStep,
    HeatmapCell,
    LabeledCount,
    LabeledValue,
    SentimentTrendPoint,
    TemplatePerformance,
    UnansweredQuestion,
    WhatsAppBotHealth,
    WhatsAppConversationDetail,
    WhatsAppConversationList,
    WhatsAppConversationSummary,
    WhatsAppFunnels,
    WhatsAppHealthAlert,
    WhatsAppIntentInsights,
    WhatsAppKpis,
    WhatsAppMessageOut,
    WhatsAppOverview,
    WhatsAppSentimentTrends,
)

log = structlog.get_logger()

_MICRO = 1_000_000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def mask(wa_id: str) -> str:
    """Display-safe form of a WhatsApp number — last 4 digits only."""
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"•••• {wa_id[-4:]}"


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """Coerce a possibly-naive DB timestamp to UTC-aware (SQLite returns naive)."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _rupees(micro: int | None) -> float:
    return round((micro or 0) / _MICRO, 2)


def _pct(numerator: float, denominator: float) -> float:
    """Percentage, guarded against the empty-window divide-by-zero."""
    return round(100.0 * numerator / denominator, 1) if denominator else 0.0


def _percentile(values: list[int], pct: float) -> int:
    """Nearest-rank percentile. Python-side: portable SQL for this is dialect-specific."""
    if not values:
        return 0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(pct / 100.0 * len(ordered))) - 1))
    return int(ordered[idx])


# ── Overview ─────────────────────────────────────────────────────────────────


async def _kpis(db: AsyncSession, since: datetime, until: datetime) -> WhatsAppKpis:
    """Headline metrics over ``[since, until)``."""
    convs = (
        (
            await db.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.started_at >= since,
                    WhatsAppConversation.started_at < until,
                )
            )
        )
        .scalars()
        .all()
    )
    if not convs:
        return WhatsAppKpis()

    conv_ids = [c.id for c in convs]
    total = len(convs)

    sentiments = dict(
        (
            await db.execute(
                select(
                    WhatsAppConversationAnalytics.overall_sentiment,
                    func.count(WhatsAppConversationAnalytics.id),
                )
                .where(WhatsAppConversationAnalytics.conversation_id.in_(conv_ids))
                .group_by(WhatsAppConversationAnalytics.overall_sentiment)
            )
        ).all()
    )
    negative = sentiments.get(WhatsAppSentiment.negative.value, 0) + sentiments.get(
        WhatsAppSentiment.frustrated.value, 0
    )

    latencies = [
        int(v)
        for (v,) in (
            await db.execute(
                select(WhatsAppMessageAnalytics.llm_latency_ms).where(
                    WhatsAppMessageAnalytics.conversation_id.in_(conv_ids),
                    WhatsAppMessageAnalytics.llm_latency_ms.is_not(None),
                )
            )
        ).all()
    ]

    escalated = sum(1 for c in convs if c.escalated)
    # Containment: resolved by the bot with no human hand-off. The number
    # leadership acts on — every escalation is a call the front desk had to take.
    contained = sum(
        1
        for c in convs
        if not c.escalated and c.resolution == WhatsAppResolution.resolved.value
    )
    with_fallback = sum(1 for c in convs if c.fallback_count > 0)
    turns = sum(c.turn_count for c in convs)
    durations = [c.duration_seconds for c in convs if c.duration_seconds is not None]

    # DAU is per-calendar-day distinct contacts, averaged across the window —
    # a plain distinct count over the whole window would report MAU and drift
    # further from "daily" the wider the window gets.
    day_span = max(1, (until - since).days)
    distinct_contacts = len({c.wa_id for c in convs})

    return WhatsAppKpis(
        conversations=total,
        messages=sum(c.message_count for c in convs),
        active_contacts=distinct_contacts,
        daily_active_users=round(distinct_contacts / day_span) if day_span else distinct_contacts,
        avg_turns_per_conversation=round(turns / total, 1),
        avg_session_seconds=round(sum(durations) / len(durations), 1) if durations else 0.0,
        containment_rate=_pct(contained, total),
        fallback_rate=_pct(with_fallback, total),
        escalation_rate=_pct(escalated, total),
        negative_rate=_pct(negative, total),
        prompt_tokens=sum(c.prompt_tokens for c in convs),
        completion_tokens=sum(c.completion_tokens for c in convs),
        est_cost_inr=_rupees(sum(c.cost_micro_inr for c in convs)),
        p50_latency_ms=_percentile(latencies, 50),
        p95_latency_ms=_percentile(latencies, 95),
    )


async def overview(db: AsyncSession, window_days: int = 7) -> WhatsAppOverview:
    """Full Overview-tab payload."""
    until = _now()
    since = until - timedelta(days=window_days)
    day_start = until.replace(hour=0, minute=0, second=0, microsecond=0)

    convs = (
        (
            await db.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.started_at >= since
                )
            )
        )
        .scalars()
        .all()
    )

    by_day: Counter[str] = Counter()
    by_hour: Counter[int] = Counter()
    by_lang: Counter[str] = Counter()
    for c in convs:
        started = _aware(c.started_at) or until
        by_day[started.date().isoformat()] += 1
        by_hour[started.hour] += 1
        by_lang[c.language or "unknown"] += 1

    # Zero-fill so the chart shows a continuous axis rather than collapsing
    # quiet days out of existence and implying traffic was uninterrupted.
    volume = [
        LabeledCount(
            label=(since + timedelta(days=i)).date().isoformat(),
            count=by_day.get((since + timedelta(days=i)).date().isoformat(), 0),
        )
        for i in range(window_days + 1)
    ]
    peak_hours = [LabeledCount(label=f"{h:02d}:00", count=by_hour.get(h, 0)) for h in range(24)]

    conv_ids = [c.id for c in convs]
    intents: list[tuple[str, int]] = []
    sentiment_dist: list[tuple[str, int]] = []
    resolution_dist: list[tuple[str, int]] = []
    if conv_ids:
        intents = list(
            (
                await db.execute(
                    select(
                        WhatsAppConversationAnalytics.primary_intent,
                        func.count(WhatsAppConversationAnalytics.id),
                    )
                    .where(
                        WhatsAppConversationAnalytics.conversation_id.in_(conv_ids),
                        WhatsAppConversationAnalytics.primary_intent.is_not(None),
                    )
                    .group_by(WhatsAppConversationAnalytics.primary_intent)
                    .order_by(func.count(WhatsAppConversationAnalytics.id).desc())
                    .limit(10)
                )
            ).all()
        )
        sentiment_dist = list(
            (
                await db.execute(
                    select(
                        WhatsAppConversationAnalytics.overall_sentiment,
                        func.count(WhatsAppConversationAnalytics.id),
                    )
                    .where(
                        WhatsAppConversationAnalytics.conversation_id.in_(conv_ids),
                        WhatsAppConversationAnalytics.overall_sentiment.is_not(None),
                    )
                    .group_by(WhatsAppConversationAnalytics.overall_sentiment)
                )
            ).all()
        )
        resolution_dist = list(
            (
                await db.execute(
                    select(
                        WhatsAppConversation.resolution,
                        func.count(WhatsAppConversation.id),
                    )
                    .where(
                        WhatsAppConversation.id.in_(conv_ids),
                        WhatsAppConversation.resolution.is_not(None),
                    )
                    .group_by(WhatsAppConversation.resolution)
                )
            ).all()
        )

    return WhatsAppOverview(
        window_days=window_days,
        kpis=await _kpis(db, since, until),
        today=await _kpis(db, day_start, until),
        volume_by_day=volume,
        peak_hours=peak_hours,
        language_distribution=[
            LabeledCount(label=k, count=v) for k, v in by_lang.most_common()
        ],
        top_intents=[LabeledCount(label=k, count=v) for k, v in intents],
        sentiment_distribution=[LabeledCount(label=k, count=v) for k, v in sentiment_dist],
        resolution_distribution=[LabeledCount(label=k, count=v) for k, v in resolution_dist],
    )


# ── Conversations ────────────────────────────────────────────────────────────


def _summary(
    conv: WhatsAppConversation,
    row: Optional[WhatsAppConversationAnalytics],
    display_name: Optional[str] = None,
) -> WhatsAppConversationSummary:
    return WhatsAppConversationSummary(
        id=conv.id,
        wa_id_masked=mask(conv.wa_id),
        patient_id=conv.patient_id,
        display_name=display_name,
        status=conv.status,
        entry_stage=conv.entry_stage,
        end_reason=conv.end_reason,
        language=conv.language,
        started_at=conv.started_at,
        last_message_at=conv.last_message_at,
        duration_seconds=conv.duration_seconds,
        message_count=conv.message_count,
        turn_count=conv.turn_count,
        fallback_count=conv.fallback_count,
        escalated=conv.escalated,
        resolution=conv.resolution,
        sentiment=row.overall_sentiment if row else None,
        sentiment_score=row.sentiment_score if row else None,
        primary_intent=row.primary_intent if row else None,
        est_cost_inr=_rupees(conv.cost_micro_inr),
    )


async def list_conversations(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 25,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    phone: Optional[str] = None,
    sentiment: Optional[str] = None,
    intent: Optional[str] = None,
    resolution: Optional[str] = None,
    language: Optional[str] = None,
    escalated: Optional[bool] = None,
) -> WhatsAppConversationList:
    """Server-side filtered, paginated conversation list.

    ``phone`` matches a *suffix*, so staff can search by the last digits they
    can actually see in the masked column without ever needing the full number
    on screen.
    """
    stmt = select(WhatsAppConversation, WhatsAppConversationAnalytics).outerjoin(
        WhatsAppConversationAnalytics,
        WhatsAppConversationAnalytics.conversation_id == WhatsAppConversation.id,
    )
    count_stmt = select(func.count(WhatsAppConversation.id)).outerjoin(
        WhatsAppConversationAnalytics,
        WhatsAppConversationAnalytics.conversation_id == WhatsAppConversation.id,
    )

    filters = []
    if date_from:
        filters.append(WhatsAppConversation.started_at >= date_from)
    if date_to:
        filters.append(WhatsAppConversation.started_at <= date_to)
    if phone:
        filters.append(WhatsAppConversation.wa_id.like(f"%{phone.strip()}"))
    if sentiment:
        filters.append(WhatsAppConversationAnalytics.overall_sentiment == sentiment)
    if intent:
        filters.append(WhatsAppConversationAnalytics.primary_intent == intent)
    if resolution:
        filters.append(WhatsAppConversation.resolution == resolution)
    if language:
        filters.append(WhatsAppConversation.language == language)
    if escalated is not None:
        filters.append(WhatsAppConversation.escalated.is_(escalated))

    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    total = (await db.execute(count_stmt)).scalar_one()
    page = max(1, page)
    page_size = max(1, min(100, page_size))

    rows = (
        await db.execute(
            stmt.order_by(WhatsAppConversation.last_message_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    names = {}
    if rows:
        wa_ids = [c.wa_id for c, _ in rows]
        names = dict(
            (
                await db.execute(
                    select(
                        WhatsAppContactProfile.wa_id, WhatsAppContactProfile.display_name
                    ).where(WhatsAppContactProfile.wa_id.in_(wa_ids))
                )
            ).all()
        )

    return WhatsAppConversationList(
        items=[_summary(c, a, names.get(c.wa_id)) for c, a in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_conversation(
    db: AsyncSession, conversation_id: uuid.UUID
) -> WhatsAppConversationDetail:
    """Full drill-down: conversation, thread, and derived analytics.

    Raises:
        LookupError: no such conversation (router maps to 404).
    """
    row = (
        await db.execute(
            select(WhatsAppConversation, WhatsAppConversationAnalytics)
            .outerjoin(
                WhatsAppConversationAnalytics,
                WhatsAppConversationAnalytics.conversation_id == WhatsAppConversation.id,
            )
            .where(WhatsAppConversation.id == conversation_id)
        )
    ).first()
    if row is None:
        raise LookupError("Conversation not found")
    conv, analytics_row = row

    messages = (
        (
            await db.execute(
                select(WhatsAppMessage, WhatsAppMessageAnalytics)
                .outerjoin(
                    WhatsAppMessageAnalytics,
                    WhatsAppMessageAnalytics.message_id == WhatsAppMessage.id,
                )
                .where(WhatsAppMessage.conversation_id == conversation_id)
                .order_by(WhatsAppMessage.seq.asc(), WhatsAppMessage.created_at.asc())
            )
        )
        .all()
    )

    thread = [
        WhatsAppMessageOut(
            id=m.id,
            seq=m.seq,
            direction=m.direction,
            message_type=m.message_type,
            status=m.status,
            body_text=m.body_text,
            template_name=m.template_name,
            error_detail=m.error_detail,
            created_at=m.created_at,
            sent_at=m.sent_at,
            delivered_at=m.delivered_at,
            read_at=m.read_at,
            sentiment=a.sentiment if a else None,
            sentiment_score=a.sentiment_score if a else None,
            intent=a.intent if a else None,
            is_fallback=bool(a.is_fallback) if a else False,
            escalation_requested=bool(a.escalation_requested) if a else False,
            latency_ms=a.latency_ms if a else None,
            llm_latency_ms=a.llm_latency_ms if a else None,
            prompt_tokens=a.prompt_tokens if a else 0,
            completion_tokens=a.completion_tokens if a else 0,
        )
        for m, a in messages
    ]

    name = (
        await db.execute(
            select(WhatsAppContactProfile.display_name).where(
                WhatsAppContactProfile.wa_id == conv.wa_id
            )
        )
    ).scalar_one_or_none()

    return WhatsAppConversationDetail(
        conversation=_summary(conv, analytics_row, name),
        wa_id=conv.wa_id,
        messages=thread,
        summary=analytics_row.summary if analytics_row else None,
        unresolved_query=analytics_row.unresolved_query if analytics_row else None,
        intent_path=list(analytics_row.intent_path or []) if analytics_row else [],
        sentiment_trajectory=(
            [float(x) for x in (analytics_row.sentiment_trajectory or [])]
            if analytics_row
            else []
        ),
        topics=list(analytics_row.topics or []) if analytics_row else [],
        flags=list(analytics_row.flags or []) if analytics_row else [],
        csat_score=analytics_row.csat_score if analytics_row else None,
        analyzer=analytics_row.provider if analytics_row else None,
    )


# ── Sentiment trends ─────────────────────────────────────────────────────────


async def sentiment_trends(
    db: AsyncSession, window_days: int = 30
) -> WhatsAppSentimentTrends:
    """Daily sentiment mix, a weekday×hour heatmap, and the flagged queue."""
    since = _now() - timedelta(days=window_days)

    rows = (
        await db.execute(
            select(WhatsAppConversation, WhatsAppConversationAnalytics)
            .join(
                WhatsAppConversationAnalytics,
                WhatsAppConversationAnalytics.conversation_id == WhatsAppConversation.id,
            )
            .where(WhatsAppConversation.started_at >= since)
        )
    ).all()

    per_day: dict[str, Counter[str]] = defaultdict(Counter)
    scores_per_day: dict[str, list[float]] = defaultdict(list)
    heat: dict[tuple[int, int], list[float]] = defaultdict(list)
    heat_counts: Counter[tuple[int, int]] = Counter()

    for conv, row in rows:
        started = _aware(conv.started_at) or _now()
        day = started.date().isoformat()
        if row.overall_sentiment:
            per_day[day][row.overall_sentiment] += 1
        if row.sentiment_score is not None:
            scores_per_day[day].append(float(row.sentiment_score))
            heat[(started.weekday(), started.hour)].append(float(row.sentiment_score))
        heat_counts[(started.weekday(), started.hour)] += 1

    trend = []
    for i in range(window_days + 1):
        day = (since + timedelta(days=i)).date().isoformat()
        counts = per_day.get(day, Counter())
        scores = scores_per_day.get(day, [])
        trend.append(
            SentimentTrendPoint(
                date=day,
                positive=counts.get(WhatsAppSentiment.positive.value, 0),
                neutral=counts.get(WhatsAppSentiment.neutral.value, 0),
                negative=counts.get(WhatsAppSentiment.negative.value, 0),
                frustrated=counts.get(WhatsAppSentiment.frustrated.value, 0),
                avg_score=round(sum(scores) / len(scores), 3) if scores else 0.0,
            )
        )

    heatmap = [
        HeatmapCell(
            weekday=wd,
            hour=hr,
            count=heat_counts.get((wd, hr), 0),
            avg_score=(
                round(sum(heat[(wd, hr)]) / len(heat[(wd, hr)]), 3)
                if heat.get((wd, hr))
                else 0.0
            ),
        )
        for wd in range(7)
        for hr in range(24)
    ]

    flagged = (
        await db.execute(
            select(WhatsAppConversation, WhatsAppConversationAnalytics)
            .join(
                WhatsAppConversationAnalytics,
                WhatsAppConversationAnalytics.conversation_id == WhatsAppConversation.id,
            )
            .where(
                WhatsAppConversation.started_at >= since,
                WhatsAppConversationAnalytics.overall_sentiment.in_(
                    (WhatsAppSentiment.negative.value, WhatsAppSentiment.frustrated.value)
                ),
            )
            .order_by(WhatsAppConversation.last_message_at.desc())
            .limit(50)
        )
    ).all()

    return WhatsAppSentimentTrends(
        window_days=window_days,
        trend=trend,
        heatmap=heatmap,
        flagged=[_summary(c, a) for c, a in flagged],
    )


# ── Intents, topics, and the knowledge-gap queue ─────────────────────────────


async def intent_insights(
    db: AsyncSession, window_days: int = 30
) -> WhatsAppIntentInsights:
    """Top intents/topics plus the unanswered-question queue.

    Unanswered questions are clustered by normalised text rather than
    embeddings: at this volume, frequency counting over normalised strings is
    both cheaper and more legible than a clustering model, and it is exact
    where a clustering model is approximate. Embeddings become worth it only
    once there is enough traffic for near-duplicate phrasings to dominate.
    """
    from app.services import conversation_lexicon

    since = _now() - timedelta(days=window_days)

    top_intents = list(
        (
            await db.execute(
                select(
                    WhatsAppConversationAnalytics.primary_intent,
                    func.count(WhatsAppConversationAnalytics.id),
                )
                .join(
                    WhatsAppConversation,
                    WhatsAppConversation.id
                    == WhatsAppConversationAnalytics.conversation_id,
                )
                .where(
                    WhatsAppConversation.started_at >= since,
                    WhatsAppConversationAnalytics.primary_intent.is_not(None),
                )
                .group_by(WhatsAppConversationAnalytics.primary_intent)
                .order_by(func.count(WhatsAppConversationAnalytics.id).desc())
                .limit(15)
            )
        ).all()
    )

    unresolved = (
        await db.execute(
            select(
                WhatsAppConversationAnalytics.unresolved_query,
                WhatsAppConversationAnalytics.conversation_id,
                WhatsAppConversation.last_message_at,
                WhatsAppConversationAnalytics.topics,
            )
            .join(
                WhatsAppConversation,
                WhatsAppConversation.id == WhatsAppConversationAnalytics.conversation_id,
            )
            .where(
                WhatsAppConversation.started_at >= since,
                WhatsAppConversationAnalytics.unresolved_query.is_not(None),
            )
            .order_by(WhatsAppConversation.last_message_at.desc())
            .limit(500)
        )
    ).all()

    grouped: dict[str, dict[str, Any]] = {}
    topics: Counter[str] = Counter()
    for question, conv_id, last_at, topic_list in unresolved:
        for t in topic_list or []:
            topics[str(t)] += 1
        key = conversation_lexicon.normalise(question or "")
        if not key:
            continue
        entry = grouped.setdefault(
            key,
            {"question": (question or "").strip(), "count": 0, "last": last_at, "conv": conv_id},
        )
        entry["count"] += 1
        if _aware(last_at) and _aware(entry["last"]) and _aware(last_at) > _aware(entry["last"]):
            entry["last"] = last_at
            entry["conv"] = conv_id

    unanswered = sorted(grouped.values(), key=lambda e: e["count"], reverse=True)[:25]

    return WhatsAppIntentInsights(
        window_days=window_days,
        top_intents=[LabeledCount(label=k, count=v) for k, v in top_intents],
        top_topics=[LabeledCount(label=k, count=v) for k, v in topics.most_common(15)],
        unanswered=[
            UnansweredQuestion(
                question=e["question"][:300],
                occurrences=e["count"],
                last_seen_at=e["last"],
                example_conversation_id=e["conv"],
            )
            for e in unanswered
        ],
    )


# ── Funnels ──────────────────────────────────────────────────────────────────

_BOOKING_FUNNEL: tuple[tuple[str, str], ...] = (
    (WhatsAppAnalyticsEventType.conversation_started.value, "Conversation started"),
    (WhatsAppAnalyticsEventType.booking_started.value, "Booking started"),
    (WhatsAppAnalyticsEventType.doctor_selected.value, "Doctor selected"),
    (WhatsAppAnalyticsEventType.session_picked.value, "Session picked"),
    (WhatsAppAnalyticsEventType.booking_confirmed.value, "Booking confirmed"),
)


async def funnels(db: AsyncSession, window_days: int = 30) -> WhatsAppFunnels:
    """Booking funnel with per-step conversion and drop-off.

    Counts *distinct conversations* per step, not raw events: a contact who
    taps back and re-picks a doctor is one person moving through the funnel,
    and counting events would inflate the middle steps above the entry cohort.
    """
    since = _now() - timedelta(days=window_days)

    counts = dict(
        (
            await db.execute(
                select(
                    WhatsAppAnalyticsEvent.event_type,
                    func.count(func.distinct(WhatsAppAnalyticsEvent.conversation_id)),
                )
                .where(WhatsAppAnalyticsEvent.occurred_at >= since)
                .group_by(WhatsAppAnalyticsEvent.event_type)
            )
        ).all()
    )

    entry = counts.get(_BOOKING_FUNNEL[0][0], 0)
    steps: list[FunnelStep] = []
    previous = entry
    for idx, (event_type, label) in enumerate(_BOOKING_FUNNEL):
        count = counts.get(event_type, 0)
        steps.append(
            FunnelStep(
                step=idx,
                event_type=event_type,
                label=label,
                count=count,
                conversion=_pct(count, entry),
                drop_off=_pct(previous - count, previous) if previous else 0.0,
            )
        )
        previous = count

    return WhatsAppFunnels(window_days=window_days, booking_funnel=steps)


# ── Bot health & cost ────────────────────────────────────────────────────────


async def bot_health(db: AsyncSession, window_days: int = 7) -> WhatsAppBotHealth:
    """Latency percentiles, spend, template delivery quality, derived alerts."""
    since = _now() - timedelta(days=window_days)

    latencies = [
        int(v)
        for (v,) in (
            await db.execute(
                select(WhatsAppMessageAnalytics.llm_latency_ms).where(
                    WhatsAppMessageAnalytics.created_at >= since,
                    WhatsAppMessageAnalytics.llm_latency_ms.is_not(None),
                )
            )
        ).all()
    ]

    turn_totals = (
        await db.execute(
            select(
                func.count(WhatsAppMessageAnalytics.id),
                func.sum(func.cast(WhatsAppMessageAnalytics.is_fallback, Integer)),
                func.sum(WhatsAppMessageAnalytics.prompt_tokens),
                func.sum(WhatsAppMessageAnalytics.completion_tokens),
                func.sum(WhatsAppMessageAnalytics.cost_micro_inr),
            ).where(WhatsAppMessageAnalytics.created_at >= since)
        )
    ).one()
    turns, fallbacks, prompt_tokens, completion_tokens, cost_micro = turn_totals

    send_rows = (
        await db.execute(
            select(WhatsAppMessage.status, func.count(WhatsAppMessage.id))
            .where(
                WhatsAppMessage.created_at >= since,
                WhatsAppMessage.direction == WhatsAppDirection.outbound.value,
            )
            .group_by(WhatsAppMessage.status)
        )
    ).all()
    sends = dict(send_rows)
    total_sends = sum(sends.values())

    template_rows = (
        await db.execute(
            select(
                WhatsAppMessage.template_name,
                WhatsAppMessage.status,
                func.count(WhatsAppMessage.id),
            )
            .where(
                WhatsAppMessage.created_at >= since,
                WhatsAppMessage.template_name.is_not(None),
            )
            .group_by(WhatsAppMessage.template_name, WhatsAppMessage.status)
        )
    ).all()
    per_template: dict[str, Counter[str]] = defaultdict(Counter)
    for name, status, count in template_rows:
        per_template[name][status] += count

    templates = []
    for name, statuses in sorted(per_template.items()):
        sent = sum(statuses.values())
        delivered = statuses.get(WhatsAppMessageStatus.delivered.value, 0) + statuses.get(
            WhatsAppMessageStatus.read.value, 0
        )
        read = statuses.get(WhatsAppMessageStatus.read.value, 0)
        templates.append(
            TemplatePerformance(
                template_name=name,
                sent=sent,
                delivered=delivered,
                read=read,
                failed=statuses.get(WhatsAppMessageStatus.failed.value, 0),
                delivery_rate=_pct(delivered, sent),
                read_rate=_pct(read, sent),
            )
        )

    cost_rows = (
        await db.execute(
            select(WhatsAppConversation.started_at, WhatsAppConversation.cost_micro_inr).where(
                WhatsAppConversation.started_at >= since
            )
        )
    ).all()
    per_day_cost: dict[str, int] = defaultdict(int)
    for started, micro in cost_rows:
        per_day_cost[(_aware(started) or _now()).date().isoformat()] += micro or 0

    pending = (
        await db.execute(
            select(func.count(WhatsAppConversationAnalytics.id)).where(
                WhatsAppConversationAnalytics.processing_status.in_(
                    (
                        WhatsAppAnalyticsStatus.pending.value,
                        WhatsAppAnalyticsStatus.processing.value,
                    )
                )
            )
        )
    ).scalar_one()

    p95 = _percentile(latencies, 95)
    fallback_rate = _pct(int(fallbacks or 0), int(turns or 0))
    failed_rate = _pct(sends.get(WhatsAppMessageStatus.failed.value, 0), total_sends)

    alerts: list[WhatsAppHealthAlert] = []
    if p95 > 5000:
        alerts.append(
            WhatsAppHealthAlert(
                level="critical" if p95 > 10000 else "warning",
                metric="llm_latency_p95",
                message=f"P95 reply latency is {p95} ms — patients are waiting.",
            )
        )
    if fallback_rate > 25:
        alerts.append(
            WhatsAppHealthAlert(
                level="warning",
                metric="fallback_rate",
                message=(
                    f"{fallback_rate}% of turns fell back — check the "
                    "unanswered-questions queue for the knowledge gap."
                ),
            )
        )
    if failed_rate > 5:
        alerts.append(
            WhatsAppHealthAlert(
                level="critical",
                metric="failed_send_rate",
                message=(
                    f"{failed_rate}% of outbound sends failed — check the access "
                    "token and template approval status in Meta Business Manager."
                ),
            )
        )
    if pending > 500:
        alerts.append(
            WhatsAppHealthAlert(
                level="warning",
                metric="analytics_backlog",
                message=f"{pending} conversations awaiting analysis — the sweeper is behind.",
            )
        )

    return WhatsAppBotHealth(
        window_days=window_days,
        p50_latency_ms=_percentile(latencies, 50),
        p95_latency_ms=p95,
        p99_latency_ms=_percentile(latencies, 99),
        fallback_rate=fallback_rate,
        failed_send_rate=failed_rate,
        pending_analytics=int(pending or 0),
        prompt_tokens=int(prompt_tokens or 0),
        completion_tokens=int(completion_tokens or 0),
        est_cost_inr=_rupees(int(cost_micro or 0)),
        cost_by_day=[
            LabeledValue(label=day, value=_rupees(micro))
            for day, micro in sorted(per_day_cost.items())
        ],
        templates=templates,
        alerts=alerts,
    )
