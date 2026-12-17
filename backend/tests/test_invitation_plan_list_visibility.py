from datetime import datetime, timedelta, timezone

from app.models import BettingPlan, PlanStatus
from app.models.invitation import Invitation, InvitationStatus
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


def test_my_plans_and_pending_count_exclude_inactive_invite_only_rows_before_pagination(photo_context):
    clock = datetime.now(timezone.utc).replace(microsecond=0)
    # Creator/member rows are retained even when an old invite is expired,
    # and an unrelated open-accept plan is not discoverable here.
    cases = [
        ("qa-expired", "photo-owner", None, PlanStatus.PENDING, InvitationStatus.PENDING, -1, 90),
        ("qa-boundary", "photo-owner", None, PlanStatus.PENDING, InvitationStatus.VIEWED, 0, 89),
        ("qa-rejected", "photo-owner", None, PlanStatus.PENDING, InvitationStatus.REJECTED, 1, 88),
        ("qa-cancelled", "photo-owner", None, PlanStatus.CANCELLED, InvitationStatus.PENDING, 1, 87),
        ("qa-stale-active", "photo-owner", None, PlanStatus.ACTIVE, InvitationStatus.VIEWED, 1, 86),
        ("qa-open-unrelated", "photo-owner", None, PlanStatus.PENDING, None, 1, 85),
        ("qa-valid", "photo-owner", None, PlanStatus.PENDING, InvitationStatus.PENDING, 1, 80),
        ("qa-valid-viewed", "photo-owner", None, PlanStatus.PENDING, InvitationStatus.VIEWED, 1, 70),
        ("qa-member", "photo-owner", "photo-outsider", PlanStatus.PENDING, InvitationStatus.VIEWED, 1, 60),
        ("qa-member-completed", "photo-owner", "photo-outsider", PlanStatus.COMPLETED, InvitationStatus.EXPIRED, -1, 50),
        ("qa-creator-cancelled", "photo-outsider", None, PlanStatus.CANCELLED, None, 1, 40),
    ]
    with Session.begin() as db:
        for ident, creator, member, status, invite_state, ttl, order in cases:
            db.add(BettingPlan(
                id=ident, creator_id=creator, participant_id=member, status=status,
                description="Synthetic private plan " + ident, bet_amount=0,
                start_date=clock - timedelta(days=1), end_date=clock + timedelta(days=5),
                creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
                created_at=clock + timedelta(seconds=order),
            ))
            if invite_state is not None:
                db.add(Invitation(
                    id=ident + "-inv", plan_id=ident, inviter_id=creator, invitee_id="photo-outsider",
                    invitee_email="outsider@example.com", status=invite_state,
                    expires_at=clock + timedelta(hours=ttl),
                ))
    c, auth = photo_context, headers("photo-outsider")
    url = "/api/betting-plans/users/photo-outsider/plans"
    stats = "/api/betting-plans/users/photo-outsider/statistics"
    pages = c.get(url, headers=auth).json()
    pending = c.get(url, params={"status": "pending"}, headers=auth).json()
    first = c.get(url, params={"limit": 1}, headers=auth).json()
    second = c.get(url, params={"limit": 1, "offset": 1}, headers=auth).json()
    counts = c.get(stats, headers=auth).json()

    assert ([x["id"] for x in pages], [x["id"] for x in pending],
            [x["id"] for x in first], [x["id"] for x in second], counts["pending_plans_count"]) == (
        ["qa-valid", "qa-valid-viewed", "qa-member", "qa-member-completed", "qa-creator-cancelled"],
        ["qa-valid", "qa-valid-viewed", "qa-member"], ["qa-valid"], ["qa-valid-viewed"], 3,
    )
    assert counts["completed_plans_count"] == 1
    assert c.get(url, headers=headers("photo-owner")).status_code == 403
    inbox = c.get("/api/invitations", headers=auth, params={"status": "expired"}).json()
    assert {row["invitation_id"] for row in inbox["invitations"]} >= {
        "qa-expired-inv", "qa-boundary-inv", "qa-cancelled-inv"
    }
    with Session() as db:
        assert db.get(Invitation, "qa-expired-inv").status == InvitationStatus.PENDING
