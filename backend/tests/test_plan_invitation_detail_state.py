from datetime import datetime, timedelta, timezone

import pytest

from app.middleware.rate_limit import RateLimitMiddleware
from app.models import BettingPlan, PlanStatus, User
from app.models.invitation import Invitation, InvitationStatus
from app.models.user import DELETED_PASSWORD_HASH
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


DETAIL = "/api/betting-plans/photo-plan"


@pytest.fixture(autouse=True)
def isolate_rate_limit_from_other_synthetic_endpoint_cases(monkeypatch):
    async def allow_fixture_calls(_self, _identity, limit):
        return True, limit, 0

    monkeypatch.setattr(RateLimitMiddleware, "_check_rate_limit", allow_fixture_calls)


@pytest.mark.parametrize(("state", "hours", "plan_state", "member", "expected"), [
    (None, 1, PlanStatus.PENDING, None, "available"),
    (InvitationStatus.PENDING, 1, PlanStatus.PENDING, None, "open"),
    (InvitationStatus.VIEWED, 1, PlanStatus.PENDING, None, "open"),
    (InvitationStatus.PENDING, 0, PlanStatus.PENDING, None, "closed"),
    (InvitationStatus.PENDING, -1, PlanStatus.PENDING, None, "closed"),
    (InvitationStatus.EXPIRED, 1, PlanStatus.PENDING, None, "closed"),
    (InvitationStatus.REJECTED, 1, PlanStatus.PENDING, None, "closed"),
    (InvitationStatus.ACCEPTED, 1, PlanStatus.WAITING_DOUBLE_CHECK, "photo-participant", "closed"),
    (InvitationStatus.VIEWED, 1, PlanStatus.CANCELLED, None, "closed"),
    (None, 1, PlanStatus.ACTIVE, "photo-participant", "closed"),
])
def test_only_creator_receives_non_sensitive_invitation_action_state(
    photo_context, state, hours, plan_state, member, expected,
):
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = plan_state
        plan.participant_id = member
        if state is not None:
            db.add(Invitation(
                id="synthetic-only-invite", plan_id=plan.id, inviter_id="photo-owner",
                invitee_id="photo-outsider", invitee_email="qa-target@example.invalid",
                invite_token="reference-synthetic-only-invite",
                status=state, expires_at=datetime.now(timezone.utc) + timedelta(hours=hours),
                delivery_status="pending_delivery",
            ))
    result = photo_context.get(DETAIL, headers=headers("photo-owner"))
    assert result.status_code == 200
    assert result.json()["invitation_state"] == expected
    assert result.json()["invite_url"] is None
    assert result.json()["invite_delivery_status"] is None
    assert "qa-target@example.invalid" not in result.text
    assert "reference-synthetic-only-invite" not in result.text

    recipient = photo_context.get(DETAIL, headers=headers("photo-outsider"))
    if expected == "open":
        assert recipient.status_code == 200
        assert recipient.json()["invitation_state"] is None
    else:
        assert recipient.status_code == 403
    if member:
        participant = photo_context.get(DETAIL, headers=headers(member))
        assert participant.status_code == 200
        assert participant.json()["invitation_state"] is None


def test_legacy_pending_invitation_to_retired_recipient_is_closed(photo_context):
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.PENDING
        plan.participant_id = None
        db.get(User, "photo-outsider").password_hash = DELETED_PASSWORD_HASH
        db.add(Invitation(
            id="synthetic-stale-target", plan_id=plan.id, inviter_id="photo-owner",
            invitee_id="photo-outsider", invitee_email="outsider@example.com",
            status=InvitationStatus.PENDING, expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
    assert photo_context.get(DETAIL, headers=headers("photo-owner")).json()["invitation_state"] == "closed"
