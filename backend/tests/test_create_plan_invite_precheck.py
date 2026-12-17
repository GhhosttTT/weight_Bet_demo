from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models import Balance, BettingPlan, Gender, Transaction, User
from app.models.growth_event import GrowthEvent
from app.models.invitation import Invitation
from app.models.user import DELETED_PASSWORD_HASH
from app.services.invitation_email_service import InvitationEmailService
from app.services.notification_service import NotificationService
from app.utils.security import create_access_token
from tests.test_create_plan_atomic_ledger import USER, local_api  # noqa: F401


@pytest.fixture
def recipients(local_api, monkeypatch):
    client, engine, _ = local_api
    with Session(engine) as db, db.begin():
        for ident, email, password_hash in (
            ("qa-valid", "qa-recipient@example.com", "synthetic-only"),
            ("qa-retired", "qa-retired@example.com", DELETED_PASSWORD_HASH),
        ):
            db.add(User(id=ident, email=email, password_hash=password_hash,
                        nickname="Synthetic recipient", gender=Gender.OTHER,
                        age=30, height=170, current_weight=76))
    deliveries = []
    monkeypatch.setattr(NotificationService, "send_plan_invitation_notification", staticmethod(
        lambda **_: deliveries.append("synthetic app notification") or SimpleNamespace(success=True)
    ))
    monkeypatch.setattr(InvitationEmailService, "deliver", staticmethod(
        lambda *_: deliveries.append("synthetic email delivery") or ("link_generated", None)
    ))
    return client, engine, deliveries


def submit(client, **invite):
    now = datetime.now(timezone.utc)
    return client.post(
        "/api/betting-plans",
        headers={"Authorization": "Bearer " + create_access_token({"sub": USER})},
        json={"bet_amount": 1, "start_date": now.isoformat(),
              "end_date": (now + timedelta(days=2)).isoformat(),
              "initial_weight": 80, "target_weight": 75, **invite},
    )


@contextmanager
def capture_writes(engine):
    writes = []

    def observe(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)

    event.listen(engine, "before_cursor_execute", observe)
    try:
        yield writes
    finally:
        event.remove(engine, "before_cursor_execute", observe)


@pytest.mark.parametrize(("invite", "code", "message"), [
    ({"invitee_id": "qa-absent"}, 404, "被邀请用户不存在"),
    ({"invitee_id": USER}, 400, "不能邀请自己"),
    ({"invitee_id": "qa-valid", "invitee_email": "different@example.com"}, 400, "邀请对象 ID 与邮箱不匹配"),
    ({"invitee_id": "qa-retired"}, 409, "邀请关联的账户已注销"),
])
def test_invalid_explicit_invitee_is_rejected_before_any_writes(recipients, invite, code, message):
    client, engine, deliveries = recipients
    with capture_writes(engine) as writes:
        response = submit(client, **invite)
    assert response.status_code == code
    assert response.json()["message"] == message
    assert writes == []
    assert deliveries == []
    with Session(engine) as db:
        assert all(db.query(model).count() == 0 for model in (BettingPlan, Transaction, Invitation, GrowthEvent))
        balance = db.get(Balance, USER)
        assert (balance.available_balance, balance.frozen_balance) == (10, 0)


@pytest.mark.parametrize(("invite", "target", "delivery"), [
    ({"invitee_id": "qa-valid", "invitee_email": "QA-Recipient@example.com"},
     "qa-valid", "synthetic app notification"),
    ({"invitee_email": "qa-unregistered@example.com"}, None, "synthetic email delivery"),
])
def test_valid_explicit_and_email_only_invites_keep_existing_paths(recipients, invite, target, delivery):
    client, engine, deliveries = recipients
    response = submit(client, **invite)
    assert response.status_code == 201
    assert deliveries == [delivery]
    with Session(engine) as db:
        invite = db.query(Invitation).one()
        assert invite.invitee_id == target
        assert invite.plan_id == response.json()["id"]
        assert db.query(BettingPlan).count() == db.query(Transaction).count() == 1


@pytest.mark.parametrize(("retire", "explicit_email", "expected"), [
    (False, None, 201),
    (False, "qa-recipient@example.com", 400),
    (True, None, 409),
])
def test_target_reloaded_after_core_commit(recipients, monkeypatch, retire, explicit_email, expected):
    from app.services.payment_service import PaymentService

    client, engine, deliveries = recipients
    real_freeze = PaymentService.freeze_funds

    def freeze_then_change_recipient_after_commit(session, *args, **kwargs):
        result = real_freeze(session, *args, **kwargs)

        def change(_):
            # Mutate through a different DB session after the preflight has
            # already read the old target but before invitation delivery.
            with Session(engine) as concurrent, concurrent.begin():
                target = concurrent.get(User, "qa-valid")
                target.email = "qa-recipient-current@example.com"
                if retire:
                    target.password_hash = DELETED_PASSWORD_HASH

        event.listen(session, "after_commit", change, once=True)
        return result

    monkeypatch.setattr(PaymentService, "freeze_funds", staticmethod(freeze_then_change_recipient_after_commit))
    extra = {"invitee_email": explicit_email} if explicit_email else {}
    response = submit(client, invitee_id="qa-valid", **extra)
    assert response.status_code == expected
    with Session(engine) as db:
        if expected == 201:
            invitation = db.query(Invitation).one()
            assert invitation.invitee_id == "qa-valid"
            assert invitation.invitee_email == "qa-recipient-current@example.com"
            assert deliveries == ["synthetic app notification"]
        else:
            assert db.query(Invitation).count() == 0
            assert deliveries == []
            balance = db.get(Balance, USER)
            assert (balance.available_balance, balance.frozen_balance) == (10, 0)
