from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.models import BettingPlan, PlanStatus
from app.models.invitation import Invitation, InvitationStatus
from app.services.notification_service import NotificationService
from app.services.payment_service import PaymentService
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


@pytest.mark.parametrize("state,offset,wanted", [
    (InvitationStatus.PENDING, -1, 409),
    (InvitationStatus.VIEWED, -1, 409),
    (InvitationStatus.PENDING, 0, 409),
    (InvitationStatus.REJECTED, 1, 409),
    (InvitationStatus.PENDING, 1, 200),
    (InvitationStatus.VIEWED, 1, 200),
    (None, 1, 200),
])
def test_accept_checks_bound_invitation_before_freeze(photo_context, monkeypatch, state, offset, wanted):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.PENDING
        plan.participant_id = None
        if state:
            db.add(Invitation(
                id="accept-synthetic", plan_id=plan.id, inviter_id="photo-owner",
                invitee_id="photo-outsider", invitee_email="outsider@example.com", status=state,
                expires_at=now + timedelta(hours=offset),
            ))
    stub_calls = []
    monkeypatch.setattr(PaymentService, "freeze_funds", staticmethod(
        lambda *args: stub_calls.append("synthetic freeze") or SimpleNamespace(success=True, error=None)
    ))
    monkeypatch.setattr(NotificationService, "send_plan_invitation_accepted_notification",
                        staticmethod(lambda *args: None))
    response = photo_context.post(
        "/api/betting-plans/photo-plan/accept", headers=headers("photo-outsider"),
        json={"initial_weight": 80, "target_weight": 75},
    )
    assert (response.status_code, len(stub_calls)) == (wanted, int(wanted == 200))
    with Session() as db:
        plan = db.get(BettingPlan, "photo-plan")
        if wanted == 409:
            assert plan.status == PlanStatus.PENDING
            assert plan.participant_id is None
            assert db.get(Invitation, "accept-synthetic").status == state
        else:
            assert plan.status == PlanStatus.WAITING_DOUBLE_CHECK
            assert plan.participant_id == "photo-outsider"
