from datetime import datetime, timedelta

import pytest

from app.models import BettingPlan, PlanStatus, Settlement, User
from app.models.user import DELETED_PASSWORD_HASH
from app.models.achievement_share import AchievementShare
from app.models.invitation import Invitation, InvitationStatus
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


def seed_history(*, owner_revoked=False, invitee="photo-owner"):
    now = datetime.utcnow()
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.COMPLETED
        db.add(Settlement(
            id="qa-history", plan_id=plan.id,
            creator_achieved=True, participant_achieved=True,
            creator_final_weight=73, participant_final_weight=74,
            creator_weight_loss=7, participant_weight_loss=6,
            creator_amount=0, participant_amount=0, platform_fee=0,
        ))
        for who in ("owner", "participant"):
            revoked = who == "owner" and owner_revoked
            db.add(AchievementShare(
                id=f"share-{who}", plan_id=plan.id, user_id=f"photo-{who}",
                share_token=f"synthetic-token-{who}", enabled=not revoked,
                revoked_at=now if revoked else None,
            ))

        # This unaccepted invitation points at the owner but does not make them a
        # participant in a third user's plan. No email delivery service is used.
        db.add(BettingPlan(
            id="qa-invite-plan", creator_id="photo-outsider", status=PlanStatus.PENDING,
            bet_amount=0, start_date=now, end_date=now + timedelta(days=5),
            creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
        ))
        db.add(Invitation(
            id="qa-invite", plan_id="qa-invite-plan", inviter_id="photo-outsider",
            invitee_id=invitee, invitee_email="owner@example.com",
            invite_token="synthetic-invitation-token", expires_at=now + timedelta(days=2),
            delivery_status="link_generated", status=InvitationStatus.PENDING,
        ))


def login_owner(client):
    login = client.post("/api/auth/login", json={"email": "owner@example.com", "password": "secret"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.parametrize("invitee", ["photo-owner", None])
def test_deleting_historical_account_withdraws_only_its_share_and_incoming_invitation(photo_context, invitee):
    seed_history(invitee=invitee)
    client = photo_context
    auth = login_owner(client) if invitee else headers("photo-owner")
    share = "/api/growth/result-shares/synthetic-token-owner"
    invite = "/api/invite/synthetic-invitation-token"
    assert client.get(share).status_code == 200
    assert client.get(invite).status_code == 200
    assert client.delete("/api/users/photo-owner", headers=auth).status_code == 200
    assert client.delete("/api/users/photo-owner", headers=auth).status_code == 401
    assert client.get(share).status_code == 404
    for suffix in ("/landing", "/og-image.svg", "/cta"):
        assert client.get(share + suffix, follow_redirects=False).status_code == 404
    assert client.get(share, headers=headers("photo-outsider")).status_code == 404
    assert client.get("/api/growth/result-shares/synthetic-token-participant").status_code == 200
    assert client.get(invite).status_code == 404
    item = client.get("/api/invitations/qa-invite", headers=headers("photo-outsider"))
    assert item.status_code == 200
    assert item.json()["status"] == "expired"
    with Session() as db:
        row = db.get(Invitation, "qa-invite")
        assert row.status == InvitationStatus.EXPIRED
        assert row.invitee_email == "unavailable@example.invalid"


def test_active_plan_leaves_links_intact_when_deletion_is_rejected(photo_context):
    seed_history()
    with Session.begin() as db:
        invitation_plan = db.get(BettingPlan, "qa-invite-plan")
        invitation_plan.participant_id = "photo-owner"
    assert photo_context.delete("/api/users/photo-owner", headers=headers("photo-owner")).status_code == 400
    assert photo_context.get("/api/growth/result-shares/synthetic-token-owner").status_code == 200
    assert photo_context.get("/api/invite/synthetic-invitation-token").status_code == 200


def test_already_revoked_share_stays_closed_without_replacing_revocation_time(photo_context):
    seed_history(owner_revoked=True)
    with Session() as db:
        revoked_at = db.get(AchievementShare, "share-owner").revoked_at
    assert photo_context.delete("/api/users/photo-owner", headers=headers("photo-owner")).status_code == 200
    assert photo_context.get("/api/growth/result-shares/synthetic-token-owner").status_code == 404
    with Session() as db:
        assert db.get(AchievementShare, "share-owner").revoked_at == revoked_at


def test_historical_anonymization_rejects_stale_public_urls_and_legacy_session(photo_context):
    seed_history()
    stale_session = headers("photo-owner")
    with Session.begin() as db:
        owner = db.get(User, "photo-owner")
        owner.email = "deleted-owner@example.invalid"
        owner.password_hash = DELETED_PASSWORD_HASH
    root = "/api/growth/result-shares/synthetic-token-owner"
    for suffix in ("", "/landing", "/og-image.svg", "/cta"):
        assert photo_context.get(root + suffix, follow_redirects=False).status_code == 404
    assert photo_context.get("/api/invite/synthetic-invitation-token").status_code == 404
    assert photo_context.delete("/api/users/photo-owner", headers=stale_session).status_code == 401
    assert photo_context.get("/api/growth/result-shares/synthetic-token-participant").status_code == 200
