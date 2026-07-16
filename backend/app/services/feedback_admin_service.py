"""Admin survey-builder service — question bank, templates, trigger rules.

Owns the definition side of the feedback engine (Phase 0):

* Question CRUD (bilingual bank items).
* Template assembly + the **i18n-parity publish gate**: a template cannot
  reach ``published`` unless it has ≥1 question and every user-facing
  string (template name + all attached question texts) exists in both
  English and Hindi — root ``CLAUDE.md`` rule #6 applied to survey
  content, which is authored at runtime rather than shipped in
  ``lib/i18n/*.ts``.
* Trigger-rule CRUD (data-driven event → template wiring).

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` and lets the
router map them to HTTP codes. Mutations are audited automatically by
``AuditMiddleware`` — no explicit audit writes here.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.feedback import (
    FeedbackQuestion,
    FeedbackTriggerRule,
    SurveyTemplate,
    SurveyTemplateQuestion,
    SurveyTemplateStatus,
)
from app.schemas.feedback import (
    QuestionCreate,
    QuestionUpdate,
    TemplateCreate,
    TemplateQuestionAttach,
    TriggerRuleCreate,
    TriggerRuleUpdate,
)

# ── Question bank ─────────────────────────────────────────────────────────────


async def list_questions(
    db: AsyncSession, *, include_inactive: bool = True
) -> list[FeedbackQuestion]:
    stmt = select(FeedbackQuestion).order_by(FeedbackQuestion.code, FeedbackQuestion.version)
    if not include_inactive:
        stmt = stmt.where(FeedbackQuestion.is_active.is_(True))
    return list((await db.execute(stmt)).scalars().all())


async def create_question(db: AsyncSession, body: QuestionCreate) -> FeedbackQuestion:
    """Create a new question-bank item.

    A repeated ``code`` starts a new version automatically (max+1) so
    published templates keep pointing at the wording respondents saw.
    """
    max_version = (
        await db.execute(
            select(func.max(FeedbackQuestion.version)).where(FeedbackQuestion.code == body.code)
        )
    ).scalar()
    question = FeedbackQuestion(
        code=body.code,
        version=(max_version or 0) + 1,
        text_en=body.text_en,
        text_hi=body.text_hi,
        scale_type=body.scale_type,
        domain=body.domain,
        population=body.population,
    )
    db.add(question)
    await db.commit()
    await db.refresh(question)
    return question


async def update_question(
    db: AsyncSession, question_id: uuid.UUID, body: QuestionUpdate
) -> FeedbackQuestion:
    """Patch texts / domain / active flag.

    Editing wording in place is allowed only while the question is not on
    any published template — otherwise historical responses would appear
    to answer different text. Create a new version instead.
    """
    question = await db.get(FeedbackQuestion, question_id)
    if question is None:
        raise LookupError("Question not found")

    if body.text_en is not None or body.text_hi is not None:
        on_published = (
            await db.execute(
                select(func.count())
                .select_from(SurveyTemplateQuestion)
                .join(SurveyTemplate, SurveyTemplateQuestion.template_id == SurveyTemplate.id)
                .where(
                    SurveyTemplateQuestion.question_id == question_id,
                    SurveyTemplate.status == SurveyTemplateStatus.published,
                )
            )
        ).scalar_one()
        if on_published:
            raise ValueError(
                "Question is on a published template — create a new version instead of editing text"
            )

    if body.text_en is not None:
        question.text_en = body.text_en
    if body.text_hi is not None:
        question.text_hi = body.text_hi
    if body.domain is not None:
        question.domain = body.domain
    if body.is_active is not None:
        question.is_active = body.is_active

    await db.commit()
    await db.refresh(question)
    return question


# ── Templates ─────────────────────────────────────────────────────────────────


async def list_templates(db: AsyncSession) -> list[tuple[SurveyTemplate, int]]:
    """Return templates with their attached-question counts (builder list view)."""
    count_sq = (
        select(
            SurveyTemplateQuestion.template_id,
            func.count(SurveyTemplateQuestion.id).label("qcount"),
        )
        .group_by(SurveyTemplateQuestion.template_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(SurveyTemplate, func.coalesce(count_sq.c.qcount, 0))
            .outerjoin(count_sq, count_sq.c.template_id == SurveyTemplate.id)
            .order_by(SurveyTemplate.code, SurveyTemplate.version)
        )
    ).all()
    return [(t, int(c)) for t, c in rows]


async def create_template(db: AsyncSession, body: TemplateCreate) -> SurveyTemplate:
    """Create a draft template; repeated ``code`` bumps the version."""
    max_version = (
        await db.execute(
            select(func.max(SurveyTemplate.version)).where(SurveyTemplate.code == body.code)
        )
    ).scalar()
    template = SurveyTemplate(
        code=body.code,
        version=(max_version or 0) + 1,
        name_en=body.name_en,
        name_hi=body.name_hi,
        instrument_type=body.instrument_type,
        expiry_days=body.expiry_days,
        remind_after_days=body.remind_after_days,
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return template


async def get_template_detail(db: AsyncSession, template_id: uuid.UUID) -> SurveyTemplate:
    """Load a template with its ordered questions (bank items eager-loaded)."""
    template = (
        await db.execute(
            select(SurveyTemplate)
            .where(SurveyTemplate.id == template_id)
            .options(
                selectinload(SurveyTemplate.questions).selectinload(
                    SurveyTemplateQuestion.question
                )
            )
        )
    ).scalar_one_or_none()
    if template is None:
        raise LookupError("Template not found")
    return template


async def attach_question(
    db: AsyncSession, template_id: uuid.UUID, body: TemplateQuestionAttach
) -> SurveyTemplateQuestion:
    """Attach a bank question to a draft template."""
    template = await db.get(SurveyTemplate, template_id)
    if template is None:
        raise LookupError("Template not found")
    if template.status != SurveyTemplateStatus.draft:
        raise ValueError("Only draft templates can be edited")

    question = await db.get(FeedbackQuestion, body.question_id)
    if question is None:
        raise LookupError("Question not found")
    if not question.is_active:
        raise ValueError("Cannot attach an inactive question")

    existing = (
        await db.execute(
            select(SurveyTemplateQuestion).where(
                SurveyTemplateQuestion.template_id == template_id,
                SurveyTemplateQuestion.question_id == body.question_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError("Question already attached to this template")

    link = SurveyTemplateQuestion(
        template_id=template_id,
        question_id=body.question_id,
        sort_order=body.sort_order,
        module=body.module,
        is_required=body.is_required,
    )
    db.add(link)
    await db.commit()
    await db.refresh(link)
    return link


async def publish_template(db: AsyncSession, template_id: uuid.UUID) -> SurveyTemplate:
    """Publish a draft template — the i18n-parity gate.

    Refuses when:
      * the template is not in ``draft``,
      * it has no attached questions,
      * ``name_hi`` is missing/blank,
      * any attached question is missing/blank ``text_hi`` (reported by
        question code so the builder UI can point at the offender).

    Raises:
        LookupError: Template not found.
        ValueError: Any gate violation (message is user-facing).
    """
    template = await get_template_detail(db, template_id)
    if template.status != SurveyTemplateStatus.draft:
        raise ValueError("Only draft templates can be published")
    if not template.questions:
        raise ValueError("Template has no questions — attach at least one before publishing")
    if not (template.name_hi or "").strip():
        raise ValueError("Hindi template name (name_hi) is required to publish")

    missing_hi = [
        link.question.code
        for link in template.questions
        if not (link.question.text_hi or "").strip()
    ]
    if missing_hi:
        raise ValueError(
            "Hindi text missing for question(s): " + ", ".join(sorted(missing_hi))
        )

    template.status = SurveyTemplateStatus.published
    template.published_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(template)
    return template


# ── Trigger rules ─────────────────────────────────────────────────────────────


async def list_trigger_rules(db: AsyncSession) -> list[FeedbackTriggerRule]:
    return list(
        (
            await db.execute(
                select(FeedbackTriggerRule).order_by(FeedbackTriggerRule.created_at.desc())
            )
        ).scalars().all()
    )


async def create_trigger_rule(db: AsyncSession, body: TriggerRuleCreate) -> FeedbackTriggerRule:
    """Create a rule pointing at a **published** template.

    Draft templates are rejected up-front (rather than silently never
    firing) so admins get immediate feedback in the builder.
    """
    template = await db.get(SurveyTemplate, body.template_id)
    if template is None:
        raise LookupError("Template not found")
    if template.status != SurveyTemplateStatus.published:
        raise ValueError("Trigger rules require a published template")

    rule = FeedbackTriggerRule(
        name=body.name,
        event_type=body.event_type,
        template_id=body.template_id,
        delay_minutes=body.delay_minutes,
        channel=body.channel,
        frequency_cap_days=body.frequency_cap_days,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


async def update_trigger_rule(
    db: AsyncSession, rule_id: uuid.UUID, body: TriggerRuleUpdate
) -> FeedbackTriggerRule:
    rule = await db.get(FeedbackTriggerRule, rule_id)
    if rule is None:
        raise LookupError("Trigger rule not found")

    if body.name is not None:
        rule.name = body.name
    if body.delay_minutes is not None:
        rule.delay_minutes = body.delay_minutes
    if body.channel is not None:
        rule.channel = body.channel
    if body.frequency_cap_days is not None:
        rule.frequency_cap_days = body.frequency_cap_days
    if body.is_active is not None:
        rule.is_active = body.is_active

    await db.commit()
    await db.refresh(rule)
    return rule
