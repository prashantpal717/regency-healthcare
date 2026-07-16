"""Feedback ecosystem Phase 0 — foundation tests.

Covers the admin survey-builder (question bank versioning, template
assembly, the i18n-parity publish gate, trigger-rule guards), the trigger
engine (invitation issuance + frequency cap), the public tokenised survey
flow (render → submit → single-use), answer/consent validation (DPDP),
and the remind/expire lifecycle sweep.

Staff JWTs are minted directly (no OTP flow for staff), matching the
other staff-portal suites.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _token(role: str, user_id: uuid.UUID | None = None) -> str:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str = "admin") -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role)}"}


# ── Builder helpers ────────────────────────────────────────────────────────────


async def _create_question(
    client: httpx.AsyncClient,
    *,
    code: str,
    text_hi: str | None = "देखभाल कैसी थी?",
    scale_type: str = "likert5",
) -> dict:
    r = await client.post(
        "/api/feedback/admin/questions",
        headers=_auth(),
        json={
            "code": code,
            "text_en": "How was your care?",
            "text_hi": text_hi,
            "scale_type": scale_type,
            "domain": "communication",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _create_template(
    client: httpx.AsyncClient,
    *,
    code: str,
    name_hi: str | None = "मुलाक़ात के बाद सर्वे",
) -> dict:
    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": code,
            "name_en": "Post-visit survey",
            "name_hi": name_hi,
            "instrument_type": "micro",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _attach(client: httpx.AsyncClient, template_id: str, question_id: str) -> None:
    r = await client.post(
        f"/api/feedback/admin/templates/{template_id}/questions",
        headers=_auth(),
        json={"question_id": question_id, "sort_order": 0},
    )
    assert r.status_code == 201, r.text


async def _published_template(client: httpx.AsyncClient, *, code: str) -> dict:
    """Question + template + attach + publish — the happy builder path."""
    question = await _create_question(client, code=f"q_{code}")
    template = await _create_template(client, code=code)
    await _attach(client, template["id"], question["id"])
    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _fire_appointment_event(
    client: httpx.AsyncClient, patient_id: str, **overrides
) -> httpx.Response:
    payload = {
        "event_type": "appointment_completed",
        "respondent_type": "patient",
        "patient_id": patient_id,
        **overrides,
    }
    return await client.post("/api/feedback/admin/events", headers=_auth(), json=payload)


# ── RBAC ───────────────────────────────────────────────────────────────────────


async def test_admin_surface_is_role_gated(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/feedback/admin/questions")
    assert r.status_code == 401
    r = await client.get("/api/feedback/admin/questions", headers=_auth("nurse"))
    assert r.status_code == 403
    r = await client.get("/api/feedback/admin/questions", headers=_auth("admin"))
    assert r.status_code == 200


# ── Question bank ──────────────────────────────────────────────────────────────


async def test_question_repeated_code_bumps_version(client: httpx.AsyncClient) -> None:
    q1 = await _create_question(client, code="nurse_care")
    q2 = await _create_question(client, code="nurse_care")
    assert q1["version"] == 1
    assert q2["version"] == 2


async def test_question_text_locked_once_published(client: httpx.AsyncClient) -> None:
    template = await _published_template(client, code="lock_check")
    detail = await client.get(
        f"/api/feedback/admin/templates/{template['id']}", headers=_auth()
    )
    question_id = detail.json()["questions"][0]["question_id"]

    r = await client.patch(
        f"/api/feedback/admin/questions/{question_id}",
        headers=_auth(),
        json={"text_en": "Reworded question?"},
    )
    assert r.status_code == 422
    assert "published" in r.json()["detail"]
    # Non-text fields stay editable.
    r = await client.patch(
        f"/api/feedback/admin/questions/{question_id}",
        headers=_auth(),
        json={"is_active": False},
    )
    assert r.status_code == 200


# ── Publish gate (i18n parity) ─────────────────────────────────────────────────


async def test_publish_blocked_without_questions(client: httpx.AsyncClient) -> None:
    template = await _create_template(client, code="empty_tpl")
    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 422
    assert "no questions" in r.json()["detail"]


async def test_publish_blocked_on_missing_hindi_question_text(
    client: httpx.AsyncClient,
) -> None:
    question = await _create_question(client, code="hi_missing", text_hi=None)
    template = await _create_template(client, code="parity_tpl")
    await _attach(client, template["id"], question["id"])

    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 422
    # Gate names the offending question code so the builder UI can point at it.
    assert "hi_missing" in r.json()["detail"]

    # Template stays draft after the refusal.
    detail = await client.get(
        f"/api/feedback/admin/templates/{template['id']}", headers=_auth()
    )
    assert detail.json()["status"] == "draft"


async def test_publish_blocked_on_missing_hindi_template_name(
    client: httpx.AsyncClient,
) -> None:
    question = await _create_question(client, code="tpl_name_check")
    template = await _create_template(client, code="name_tpl", name_hi=None)
    await _attach(client, template["id"], question["id"])

    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 422
    assert "name_hi" in r.json()["detail"]


async def test_publish_happy_path(client: httpx.AsyncClient) -> None:
    template = await _published_template(client, code="happy_tpl")
    assert template["status"] == "published"
    assert template["published_at"] is not None


# ── Trigger rules + engine ─────────────────────────────────────────────────────


async def test_trigger_rule_requires_published_template(client: httpx.AsyncClient) -> None:
    draft = await _create_template(client, code="draft_only")
    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "Post appointment",
            "event_type": "appointment_completed",
            "template_id": draft["id"],
        },
    )
    assert r.status_code == 422
    assert "published" in r.json()["detail"]


async def test_event_issues_invitation_and_frequency_cap(
    client: httpx.AsyncClient, patient_with_consent
) -> None:
    patient, _user = patient_with_consent
    template = await _published_template(client, code="post_appt")
    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "Post appointment micro",
            "event_type": "appointment_completed",
            "template_id": template["id"],
            "delay_minutes": 0,
            "frequency_cap_days": 7,
        },
    )
    assert r.status_code == 201, r.text

    fired = await _fire_appointment_event(client, str(patient.id))
    assert fired.status_code == 201, fired.text
    invitations = fired.json()
    assert len(invitations) == 1
    assert invitations[0]["status"] == "issued"
    assert invitations[0]["token"]

    # Same respondent inside the 7-day cap window → engine skips silently.
    refired = await _fire_appointment_event(client, str(patient.id))
    assert refired.status_code == 201
    assert refired.json() == []


async def test_event_requires_matching_respondent_id(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/feedback/admin/events",
        headers=_auth(),
        json={"event_type": "appointment_completed", "respondent_type": "patient"},
    )
    assert r.status_code == 422
    assert "patient_id" in r.json()["detail"]


# ── Public tokenised survey flow ───────────────────────────────────────────────


async def _issued_token(client: httpx.AsyncClient, patient, *, code: str) -> str:
    template = await _published_template(client, code=code)
    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": f"rule {code}",
            "event_type": "appointment_completed",
            "template_id": template["id"],
            "delay_minutes": 0,
        },
    )
    assert r.status_code == 201
    fired = await _fire_appointment_event(client, str(patient.id))
    return fired.json()[0]["token"]


async def test_token_render_and_single_use_submit(
    client: httpx.AsyncClient, patient_with_consent
) -> None:
    patient, _user = patient_with_consent
    token = await _issued_token(client, patient, code="flow_tpl")

    # Render payload is bilingual and identity-free.
    r = await client.get(f"/api/feedback/invitations/{token}")
    assert r.status_code == 200, r.text
    survey = r.json()
    assert survey["template_name_hi"] == "मुलाक़ात के बाद सर्वे"
    assert len(survey["questions"]) == 1
    assert "patient" not in r.text  # no respondent identity in the payload
    question_id = survey["questions"][0]["question_id"]

    submit = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={
            "answers": [{"question_id": question_id, "score": 4}],
            "language": "hi",
            "consent_policy_version": "1.0",
        },
    )
    assert submit.status_code == 201, submit.text

    # Single-use: the second submission and re-render are both gone.
    again = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={
            "answers": [{"question_id": question_id, "score": 4}],
            "consent_policy_version": "1.0",
        },
    )
    assert again.status_code == 410
    assert (await client.get(f"/api/feedback/invitations/{token}")).status_code == 410


async def test_unknown_token_is_404(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/feedback/invitations/not-a-real-token")
    assert r.status_code == 404


async def test_submit_validation_rules(
    client: httpx.AsyncClient, patient_with_consent
) -> None:
    patient, _user = patient_with_consent
    token = await _issued_token(client, patient, code="valid_tpl")
    survey = (await client.get(f"/api/feedback/invitations/{token}")).json()
    question_id = survey["questions"][0]["question_id"]

    # DPDP: patient submissions must carry the consent policy version.
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={"answers": [{"question_id": question_id, "score": 4}]},
    )
    assert r.status_code == 422
    assert "consent" in r.json()["detail"]

    # Likert score out of bounds.
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={
            "answers": [{"question_id": question_id, "score": 9}],
            "consent_policy_version": "1.0",
        },
    )
    assert r.status_code == 422

    # Answer for a question that is not on the survey.
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={
            "answers": [{"question_id": str(uuid.uuid4()), "score": 4}],
            "consent_policy_version": "1.0",
        },
    )
    assert r.status_code == 422

    # Missing required answer.
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={"answers": [], "consent_policy_version": "1.0"},
    )
    # Pydantic min_length=1 on answers rejects before the service does.
    assert r.status_code == 422

    # Invitation stayed answerable through all the failed attempts.
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={
            "answers": [{"question_id": question_id, "score": 5}],
            "consent_policy_version": "1.0",
        },
    )
    assert r.status_code == 201


# ── Lifecycle sweep ────────────────────────────────────────────────────────────


async def test_lifecycle_sweep_reminds_and_expires(
    client: httpx.AsyncClient, db: AsyncSession, patient_with_consent
) -> None:
    from app.models.feedback import FeedbackInvitation
    from app.services.feedback_service import run_lifecycle_sweep

    patient, _user = patient_with_consent
    token_remind = await _issued_token(client, patient, code="sweep_remind")

    invitation = (
        await db.execute(
            FeedbackInvitation.__table__.select().where(
                FeedbackInvitation.token == token_remind
            )
        )
    ).one()
    now = datetime.now(timezone.utc)

    # Past remind window → reminded; still answerable.
    await db.execute(
        FeedbackInvitation.__table__.update()
        .where(FeedbackInvitation.token == token_remind)
        .values(remind_at=now - timedelta(hours=1))
    )
    await db.commit()
    counts = await run_lifecycle_sweep(db)
    assert counts["reminded"] == 1
    assert (await client.get(f"/api/feedback/invitations/{token_remind}")).status_code == 200

    # Past expiry → expired; token is gone. Idempotent on re-run.
    await db.execute(
        FeedbackInvitation.__table__.update()
        .where(FeedbackInvitation.token == token_remind)
        .values(expires_at=now - timedelta(hours=1))
    )
    await db.commit()
    counts = await run_lifecycle_sweep(db)
    assert counts["expired"] == 1
    assert (await client.get(f"/api/feedback/invitations/{token_remind}")).status_code == 410
    counts = await run_lifecycle_sweep(db)
    assert counts == {"reminded": 0, "expired": 0}
    assert invitation is not None  # silence unused warning — row existed pre-sweep
