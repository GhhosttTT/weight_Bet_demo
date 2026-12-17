"""Regression coverage for the peer review and invitation HTTP entry points."""
from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    AuditLog, BettingPlan, CheckIn, Gender, Invitation, InvitationStatus,
    PlanStatus, ReviewStatus, Transaction, TransactionStatus, TransactionType, User,
)
from app.models.balance import Balance
from app.utils.security import create_access_token


@pytest.fixture
def sandbox():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    ids = {name: str(uuid4()) for name in ("author", "peer", "other", "admin")}
    with session() as db:
        for name, user_id in ids.items():
            db.add(User(
                id=user_id, email=f"{name}@example.com", password_hash="fixture-only",
                nickname=name, gender=Gender.OTHER, age=30, height=170, current_weight=72,
                role="admin" if name == "admin" else "user",
            ))
        db.commit()

    def override_db():
        with session() as db:
            yield db

    original = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app, base_url="http://127.0.0.1") as client:
            def api(actor, method, path, **kwargs):
                token = create_access_token({"sub": ids[actor]})
                return client.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs)
            yield session, ids, api, client
    finally:
        if original:
            app.dependency_overrides[get_db] = original
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def plan_record(db, ids, status=PlanStatus.ACTIVE, peer=True):
    now = datetime.utcnow()
    plan = BettingPlan(
        id=str(uuid4()), creator_id=ids["author"],
        participant_id=ids["peer"] if peer else None, status=status, bet_amount=10,
        start_date=now - timedelta(days=1), end_date=now + timedelta(days=3),
        creator_initial_weight=72, creator_target_weight=68, creator_target_weight_loss=4,
    )
    db.add(plan)
    return plan


def invite_record(db, ids, plan, status=InvitationStatus.PENDING):
    inv = Invitation(
        id=str(uuid4()), plan_id=plan.id, inviter_id=ids["author"],
        invitee_id=ids["peer"], invitee_email="peer@example.com",
        invite_token=uuid4().hex, expires_at=datetime.utcnow() + timedelta(days=1),
        status=status,
    )
    db.add(inv)
    return inv


def local_freeze(db, user_id, plan_id):
    balance = db.query(Balance).filter_by(user_id=user_id).one_or_none()
    if balance is None:
        db.add(Balance(user_id=user_id, available_balance=0, frozen_balance=10))
    else:
        balance.frozen_balance += 10
    db.add(Transaction(
        id=str(uuid4()), user_id=user_id, related_plan_id=plan_id, type=TransactionType.FREEZE,
        status=TransactionStatus.COMPLETED, amount=10,
    ))


@pytest.mark.parametrize("first_actor,first_result", [("peer", "approved"), ("admin", "rejected")])
def test_peer_and_admin_cannot_rewrite_a_terminal_review(sandbox, first_actor, first_result):
    session, ids, api, _ = sandbox
    with session() as db:
        plan = plan_record(db, ids)
        check_id = str(uuid4())
        db.add(CheckIn(id=check_id, user_id=ids["author"], plan_id=plan.id, weight=70,
                       check_in_date=date.today(), review_status=ReviewStatus.PENDING))
        plan_id = plan.id
        db.commit()
    peer_path = f"/api/check-ins/{check_id}/review"
    admin_path = f"/api/admin/check-ins/{check_id}/review"
    for role in ("author", "other", "admin"):
        assert api(role, "POST", peer_path, json={"review_status": "approved"}).status_code == 403
    assert api("peer", "POST", peer_path, json={"review_status": "pending"}).status_code == 422
    first_path, first_method = (peer_path, "POST") if first_actor == "peer" else (admin_path, "PATCH")
    assert api(first_actor, first_method, first_path, json={"review_status": first_result}).status_code == 200
    for second_result in ("approved", "rejected"):
        assert api("peer", "POST", peer_path, json={"review_status": second_result}).status_code == 409
        assert api("admin", "PATCH", admin_path, json={"review_status": second_result}).status_code == 409
    progress = api("author", "GET", f"/api/check-ins/plan/{plan_id}/progress")
    assert progress.status_code == 200
    assert progress.json()["check_in_count"] == (1 if first_result == "approved" else 0)
    with session() as db:
        record = db.query(CheckIn).filter_by(id=check_id).one()
        assert record.review_status.value == first_result and record.reviewer_id == ids[first_actor]
        logs = db.query(AuditLog).filter_by(resource_type="check_in", resource_id=record.id).all()
        assert len(logs) == 1
        assert logs[0].user_id == ids[first_actor]
        assert logs[0].details == {"review_status": first_result}


@pytest.mark.parametrize("route,initial,inv_initial,body", [
    ("cancel", PlanStatus.PENDING, InvitationStatus.PENDING, None),
    ("revoke", PlanStatus.PENDING, InvitationStatus.VIEWED, None),
    ("doublecheck", PlanStatus.WAITING_DOUBLE_CHECK, InvitationStatus.ACCEPTED, {"action": "cancel"}),
])
def test_plan_cancel_expires_only_its_invite_and_blocks_stale_actions(sandbox, route, initial, inv_initial, body):
    session, ids, api, client = sandbox
    with session() as db:
        first = plan_record(db, ids, initial, peer=initial == PlanStatus.WAITING_DOUBLE_CHECK)
        inv = invite_record(db, ids, first, inv_initial)
        successor = plan_record(db, ids, PlanStatus.PENDING, peer=False)
        next_inv = invite_record(db, ids, successor)
        local_freeze(db, ids["author"], first.id)
        if first.participant_id:
            local_freeze(db, first.participant_id, first.id)
        plan_id, old_id, old_token, next_id = first.id, inv.id, inv.invite_token, next_inv.id
        db.commit()

    action = f"/api/betting-plans/{plan_id}/{route}"
    params = {"json": body} if body else {}
    assert api("peer", "POST", action, **params).status_code == 403
    result = api("author", "POST", action, **params)
    assert result.status_code == 200
    if route == "doublecheck":
        assert result.json()["id"] == plan_id and result.json()["status"] == "cancelled"

    with session() as db:
        assert db.query(Invitation).filter_by(id=old_id).one().status == InvitationStatus.EXPIRED
        assert db.query(Invitation).filter_by(id=next_id).one().status == InvitationStatus.PENDING
        releases = db.query(Transaction).filter_by(related_plan_id=plan_id, type=TransactionType.UNFREEZE)
        assert releases.count() == (2 if initial == PlanStatus.WAITING_DOUBLE_CHECK else 1)

    invitation_base = f"/api/invitations/{old_id}"
    queue = api("peer", "GET", "/api/invitations?status=pending")
    assert {i["invitation_id"] for i in queue.json()["invitations"]} == {next_id}
    assert api("peer", "GET", invitation_base).json()["status"] == "expired"
    assert client.get(f"/api/invite/{old_token}").status_code == 404
    assert api("peer", "POST", f"/api/invite/{old_token}/claim").status_code == 409
    assert api("peer", "POST", invitation_base + "/view").status_code == 409
    assert api("peer", "POST", invitation_base + "/mark-seen").status_code == 409
    assert api("author", "POST", invitation_base + "/resend").status_code == 409
    assert api("peer", "POST", f"/api/betting-plans/{plan_id}/reject").status_code in (400, 403)
    pending = api("peer", "GET", "/api/me/pending-actions").json()["invitations"]
    assert {i["id"] for i in pending} == {next_id}


def test_legacy_cancelled_invitation_is_not_actionable_and_unsuccessful_cancel_keeps_invite(sandbox):
    session, ids, api, client = sandbox
    with session() as db:
        old = plan_record(db, ids, PlanStatus.CANCELLED, peer=False)
        old_inv = invite_record(db, ids, old)
        retry = plan_record(db, ids, PlanStatus.PENDING, peer=False)
        retry_inv = invite_record(db, ids, retry)
        old_token, old_inv_id, retry_plan_id, retry_inv_id = old_inv.invite_token, old_inv.id, retry.id, retry_inv.id
        db.commit()

    assert client.get(f"/api/invite/{old_token}").status_code == 404
    assert api("peer", "GET", f"/api/invitations/{old_inv_id}").json()["status"] == "expired"
    assert api("peer", "POST", f"/api/invitations/{old_inv_id}/mark-seen").status_code == 409
    assert api("author", "POST", f"/api/betting-plans/{retry_plan_id}/cancel").status_code == 500
    with session() as db:
        assert db.query(BettingPlan).filter_by(id=retry_plan_id).one().status == PlanStatus.PENDING
        assert db.query(Invitation).filter_by(id=retry_inv_id).one().status == InvitationStatus.PENDING
