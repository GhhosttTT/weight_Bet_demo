from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models import BettingPlan, PlanStatus, User
from app.models.invitation import Invitation, InvitationStatus
from app.models.user import DELETED_PASSWORD_HASH
from app.services.invitation_service import InvitationService
from app.services.notification_service import NotificationService
from app.services.user_service import UserService
from tests.test_check_in_photo_security import Session, photo_context  # noqa: F401


def test_cannot_create_invite_addressed_to_retired_account(photo_context, monkeypatch):
    with Session.begin() as db:
        owner = db.get(User, "photo-outsider")
        owner.password_hash = DELETED_PASSWORD_HASH
        owner.email = "retired@example.invalid"
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.PENDING
        plan.participant_id = None

    calls = []
    monkeypatch.setattr(NotificationService, "send_plan_invitation_notification", staticmethod(
        lambda *args, **kwargs: calls.append("synthetic notification") or SimpleNamespace(success=True)
    ))
    with Session() as db:
        with pytest.raises(HTTPException) as caught:
            InvitationService.create_invitation(db, "photo-plan", "photo-owner", "retired@example.invalid")
        assert caught.value.status_code == 409
        assert caught.value.detail == "邀请关联的账户已注销"
        assert db.query(Invitation).count() == 0
    assert calls == []


def test_stale_resolved_target_is_rechecked_after_account_retirement(photo_context, monkeypatch):
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.PENDING
        plan.participant_id = None

    original = InvitationService.lock_live_invitation_accounts

    def interleave(db, *account_ids):
        assert "photo-outsider" in account_ids
        with Session() as deletion:
            UserService.delete_user_account(deletion, "photo-outsider", "photo-outsider")
        return original(db, *account_ids)

    monkeypatch.setattr(InvitationService, "lock_live_invitation_accounts", staticmethod(interleave))
    with Session() as create:
        with pytest.raises(HTTPException) as caught:
            InvitationService.create_invitation(create, "photo-plan", "photo-owner", "outsider@example.com")
        assert caught.value.detail == "邀请关联的账户已注销"
    with Session() as check:
        assert check.get(User, "photo-outsider").password_hash == DELETED_PASSWORD_HASH
        assert check.query(Invitation).count() == 0


def test_stale_claim_cannot_rebind_an_expired_invitation(photo_context, monkeypatch):
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.PENDING
        plan.participant_id = None
        db.add(Invitation(
            id="synthetic-old-invite", plan_id=plan.id, inviter_id="photo-owner",
            invitee_email="outsider@example.com", invite_token="synthetic-claim",
            status=InvitationStatus.PENDING, expires_at=datetime.utcnow() + timedelta(days=1),
        ))
    original = InvitationService.lock_live_invitation_accounts

    def interleave(db, *account_ids):
        with Session() as deletion:
            UserService.delete_user_account(deletion, "photo-outsider", "photo-outsider")
        return original(db, *account_ids)

    monkeypatch.setattr(InvitationService, "lock_live_invitation_accounts", staticmethod(interleave))
    from tests.test_check_in_photo_security import headers
    response = photo_context.post("/api/invite/synthetic-claim/claim", headers=headers("photo-outsider"))
    assert response.status_code == 409
    assert response.json()["message"] == "邀请关联的账户已注销"
    with Session() as check:
        invitation = check.get(Invitation, "synthetic-old-invite")
        assert invitation.invitee_id is None
        assert invitation.status == InvitationStatus.EXPIRED


def test_new_email_registration_can_still_bind_an_invitation(photo_context):
    from app.schemas.auth import RegisterRequest
    from app.services.auth_service import AuthService

    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.status = PlanStatus.PENDING
        plan.participant_id = None
        db.add(Invitation(
            id="fresh-email-invite", plan_id=plan.id, inviter_id="photo-owner",
            invitee_email="new-member@example.com", invite_token="new-synthetic-invite",
            status=InvitationStatus.PENDING, expires_at=datetime.utcnow() + timedelta(days=1),
        ))
    with Session() as register:
        created = AuthService.register(register, RegisterRequest(
            email="new-member@example.com", password="synthetic-password",
            nickname="Synthetic new member", gender="other", age=25, height=170,
            current_weight=75, referral_code="invite:new-synthetic-invite",
        ))
    with Session() as db:
        invitation = db.get(Invitation, "fresh-email-invite")
        assert invitation.invitee_id == created.user_id
        assert invitation.status == InvitationStatus.PENDING
