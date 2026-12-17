from datetime import datetime, timedelta, timezone

import pytest

from app.models import BettingPlan, PlanStatus
from app.models.invitation import Invitation, InvitationStatus
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


@pytest.mark.parametrize("state,plan_status,offset,expected,remind", [
    (InvitationStatus.PENDING, PlanStatus.PENDING, -1, "expired", False),
    (InvitationStatus.VIEWED, PlanStatus.PENDING, -1, "expired", False),
    (InvitationStatus.PENDING, PlanStatus.PENDING, 0, "expired", False),
    (InvitationStatus.PENDING, PlanStatus.PENDING, 1, "pending", True),
    (InvitationStatus.VIEWED, PlanStatus.PENDING, 1, "viewed", False),
    (InvitationStatus.PENDING, PlanStatus.CANCELLED, 1, "expired", False),
    (InvitationStatus.VIEWED, PlanStatus.ACTIVE, 1, "expired", False),
    (InvitationStatus.ACCEPTED, PlanStatus.COMPLETED, -1, "accepted", False),
    (InvitationStatus.ACCEPTED, PlanStatus.CANCELLED, 1, "expired", False),
    (InvitationStatus.REJECTED, PlanStatus.PENDING, -1, "rejected", False),
])
def test_invitations_show_effective_state_without_changing_history(
    photo_context, state, plan_status, offset, expected, remind
):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with Session.begin() as db:
        db.get(BettingPlan, "photo-plan").status = plan_status
        db.add(Invitation(
            id="inbox-synthetic", plan_id="photo-plan", inviter_id="photo-owner",
            invitee_id="photo-outsider", invitee_email="outsider@example.com",
            status=state, expires_at=now + timedelta(hours=offset),
        ))
    auth = headers("photo-outsider")
    pending = photo_context.get("/api/me/pending-actions", headers=auth)
    details = photo_context.get("/api/invitations/inbox-synthetic", headers=auth)
    full = photo_context.get("/api/invitations", headers=auth)
    filtered = photo_context.get("/api/invitations", headers=auth, params={"status": expected})
    assert pending.status_code == details.status_code == full.status_code == filtered.status_code == 200

    assert (
        bool(pending.json()["invitations"]),
        details.json()["status"],
        [row["status"] for row in full.json()["invitations"]],
        [row["status"] for row in filtered.json()["invitations"]],
    ) == (remind, expected, [expected], [expected])
    if state.value != expected:
        original = photo_context.get("/api/invitations", headers=auth, params={"status": state.value})
        assert original.json()["invitations"] == []

    with Session() as db:
        row = db.get(Invitation, "inbox-synthetic")
        assert row.status == state
        assert row.invitee_id == "photo-outsider"
